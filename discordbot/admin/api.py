"""What the admin app can read and change. Each action takes the request's JSON and
returns JSON. server.py makes sure only the signed-in owner gets here."""
from __future__ import annotations

import math
import time
from dataclasses import asdict
from datetime import datetime, timedelta

from .. import config
from ..channels.envelope import DISCORD_CAN
from ..chatlog import ChatLog
from ..keystore import SHARED, KeyStore, KeyStoreError, Rejected
from ..limits import UserLimiter
from ..models import build_plan, find_keys, load_models, paid_limits, provider_title
from ..orchestrator.prompt import prompt_parts
from ..personas import PersonaStore
from ..rotation import RestingKeys
from ..settings import Settings
from ..skills import SkillStore
from ..status import read_status
from ..usage import UsageLedger, day_start, month_start
from . import discord_check

CHART_DAYS = 14


def _number(body: dict, name: str, low: float, high: float, whole: bool = False) -> float:
    value = body.get(name)
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) \
            or not low <= value <= high or (whole and value != int(value)):
        raise Rejected(f"Enter a {'whole ' if whole else ''}number from {low:g} to {high:,.15g}.")
    return int(value) if whole else float(value)


def _text(body: dict, name: str, longest: int) -> str:
    value = body.get(name)
    if not isinstance(value, str) or len(value) > longest:
        raise Rejected(f"That text is too long. The most is {longest:,} characters." if isinstance(value, str)
                       else f"Missing: {name}.")
    return value.replace("\r\n", "\n")


def _id(body: dict, name: str = "id") -> int:
    return int(_number(body, name, 1, 2**53, whole=True))


def _day(ts: float) -> str:
    return datetime.fromtimestamp(ts).astimezone().date().isoformat()


def _days(count: int = CHART_DAYS) -> dict[str, int]:
    """The last days, today included, each with 0."""
    today = datetime.now().astimezone().date()
    return {(today - timedelta(days=n)).isoformat(): 0 for n in range(count - 1, -1, -1)}


class Api:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self.store = KeyStore()
        self.ledger = UsageLedger()
        self.resting = RestingKeys()
        self.limiter = UserLimiter(cfg.user_limits)
        self.chats = ChatLog()
        self.personas = PersonaStore(cfg.personas_dir)
        self.skills = SkillStore(cfg.skills_dir)
        self.actions = {
            "shell": self.shell, "overview": self.overview,
            "chats": self.list_chats, "chats/open": self.open_chat, "chats/delete": self.delete_chats,
            "chats/keep": self.keep_chats,
            "personas": self.list_personas, "personas/open": self.open_persona, "personas/save": self.save_persona,
            "personas/remove": self.remove_persona, "personas/default": self.default_persona,
            "prompt": self.prompt, "prompt/save": self.save_prompt,
            "skills": self.list_skills, "skills/open": self.open_skill, "skills/change": self.change_skill,
            "keys": self.keys, "keys/add": self.add_key, "keys/remove": self.remove_key, "keys/switch": self.switch_key,
            "keys/retry": self.retry_key, "keys/discord": self.check_discord, "keys/import": self.import_keys,
            "lists/add": self.add_list, "lists/edit": self.edit_list, "lists/use": self.use_list,
            "lists/remove": self.remove_list,
            "spending": self.spending, "spending/save": self.save_spending,
            "people": self.people, "people/save": self.save_people, "people/reset": self.reset_people,
        }

    # --------------------------------------------------------------- overview
    def _plan(self):
        """The models in order, and what is wrong with the saved keys, if anything."""
        problem = ""
        env = config.read_env_file()
        try:
            env |= self.store.load()
        except KeyStoreError as exc:
            problem = str(exc)
        return build_plan(load_models(), env), env, problem

    def overview(self, body: dict) -> dict:
        plan, env, problem = self._plan()
        today = day_start()
        used, resting = self.ledger.rows_since(today), self.resting.now()
        may_spend = self.ledger.within(plan.limits)
        order: list[dict] = []
        for d in plan.deployments:
            rest = self.resting.state(d.id, resting)
            state = {"reason": rest[0], "until": rest[1]} if rest else \
                {"reason": "off" if not plan.limits.allow_paid else "limit"} if not d.free and not may_spend else None
            same = next((o for o in order if o["model"] == d.model and o["provider"] == d.provider), None)
            if same is None:
                order.append({"provider": d.provider, "title": provider_title(plan.raw, d.provider), "model": d.model, "free": d.free, "resting": state})
            elif state is None:
                same["resting"] = None                # another key for it still works
        days = _days()
        for ts in self.chats.per_day(today - CHART_DAYS * 86400):
            if (day := _day(ts)) in days:
                days[day] += 1
        return {
            "status": read_status(),
            "persona": self._default(),
            "problem": problem,
            "discord_token": bool(env.get("DISCORD_TOKEN", "").strip()),
            "warnings": plan.warnings,
            "order": order,
            "days": [{"day": day, "messages": n} for day, n in days.items()],
            "today": {"spent": self.ledger.paid_since(today), "limit": plan.limits.daily_usd, "saved": sum(r.list_usd for r in used if r.free),
                      "failed": sum(r.failed for r in used)},
            "pending_skills": self.skills.list_pending(),
            "keeps_chats": Settings.load().chat_days > 0,
            "recent": self.chats.conversations(limit=6),
        }

    def shell(self, body: dict) -> dict:
        """What the sidebar and the quick search show on every page."""
        return {"status": read_status(), "pending": len(self.skills.list_pending()),
                "recent": [{"id": c["id"], "title": c["title"]} for c in self.chats.conversations(limit=8)],
                "personas": self.personas.list_names()}

    # ------------------------------------------------------------------ chats
    def list_chats(self, body: dict) -> dict:
        return {"chats": self.chats.conversations(str(body.get("search") or "")[:200]),
                "keep_days": Settings.load().chat_days}

    def open_chat(self, body: dict) -> dict:
        before = _id(body, "before") if body.get("before") is not None else None
        messages = self.chats.messages(_text(body, "id", 200), before, limit=50)
        return {"messages": messages, "more": len(messages) == 50}

    def delete_chats(self, body: dict) -> dict:
        if body.get("everything") is True:
            self.chats.delete()
        else:
            self.chats.delete(_text(body, "id", 200))
        return self.list_chats({})

    def keep_chats(self, body: dict) -> dict:
        settings = Settings.load()
        settings.chat_days = _number(body, "days", 0, 3650, whole=True)
        settings.save()
        self.chats.prune(settings.chat_days)
        return self.list_chats({})

    # ----------------------------------------------------------- personalities
    def _default(self) -> str:
        return Settings.load().default_persona or self.cfg.default_persona

    def list_personas(self, body: dict) -> dict:
        found = [(name, self.personas.get(name)) for name in self.personas.list_names()]
        used = self.chats.per_persona()
        return {"default": self._default(),
                "personas": [{"name": name, "description": p.description, "start": p.prompt[:200],
                              "answers": used.get(p.name, 0)} for name, p in found]}

    def _known_persona(self, body: dict) -> str:
        name = _text(body, "name", 100)
        if name not in self.personas.list_names():       # also rules out paths
            raise Rejected("There is no such personality.")
        return name

    def open_persona(self, body: dict) -> dict:
        name = self._known_persona(body)
        persona = self.personas.get(name)
        return {"name": name, "description": persona.description, "prompt": persona.prompt,
                "default": name == self._default(),
                "versions": [{"number": n, "description": p.description, "prompt": p.prompt}
                             for n, p in self.personas.versions(name)[:20]]}

    def save_persona(self, body: dict) -> dict:
        name, prompt = _text(body, "name", 60).strip(), _text(body, "prompt", 20000)
        if not prompt.strip():
            raise Rejected("Write how this personality should talk and behave.")
        if not any(c.isascii() and c.isalnum() for c in name):
            raise Rejected("Give it a name with letters or numbers.")
        if body.get("new") is True and self.personas.clean_name(name) in self.personas.list_names():
            raise Rejected("There is already a personality with that name.")
        saved = self.personas.save(name, " ".join(_text(body, "description", 300).split()), prompt)
        return self.open_persona({"name": saved.path.parent.name})

    def remove_persona(self, body: dict) -> dict:
        name = self._known_persona(body)
        if name == self._default():
            raise Rejected("This is the default. Make another one the default first.")
        self.personas.remove(name)
        return self.list_personas({})

    def default_persona(self, body: dict) -> dict:
        name, settings = self._known_persona(body), Settings.load()
        settings.default_persona = name
        settings.save()
        return self.open_persona({"name": name})

    # ----------------------------------------------------------------- prompt
    def prompt(self, body: dict) -> dict:
        settings = Settings.load()
        name = self._known_persona(body) if body.get("name") else self._default()
        longest = settings.max_reply_chars if settings.max_reply_chars is not None else self.cfg.reply.max_chars
        parts = prompt_parts(self.personas.get(name).prompt, "discord", DISCORD_CAN, longest, settings.house_rules)
        return {"name": name, "names": self.personas.list_names(), "house_rules": settings.house_rules,
                "max_reply_chars": longest, "parts": [{"title": title, "text": text.strip()} for title, text in parts],
                "tokens": sum(len(text) for _, text in parts) // 4}

    def save_prompt(self, body: dict) -> dict:
        settings = Settings.load()
        settings.house_rules = _text(body, "house_rules", 8000)
        settings.max_reply_chars = _number(body, "max_reply_chars", 0, 20000, whole=True)
        settings.save()
        return self.prompt(body)

    # ----------------------------------------------------------------- skills
    def list_skills(self, body: dict) -> dict:
        def describe(names: list[str]) -> list[dict]:
            return [{"name": name, "description": self.skills.description(name)} for name in names]
        return {"live": describe(self.skills.list_live()), "pending": describe(self.skills.list_pending())}

    def open_skill(self, body: dict) -> dict:
        name = _text(body, "name", 100)
        if name not in self.skills.list_live() + self.skills.list_pending():
            raise Rejected("There is no such skill.")
        return {"name": name, "live": name in self.skills.list_live(), "text": self.skills.text(name),
                "files": [f for f in self.skills.files(name) if f != "SKILL.md"]}

    def change_skill(self, body: dict) -> dict:
        change = {"approve": self.skills.approve, "reject": self.skills.reject,
                  "off": self.skills.turn_off}.get(str(body.get("change")))
        if change is None or not change(_text(body, "name", 100)):
            raise Rejected("There is no such skill.")
        return self.list_skills({})

    # ------------------------------------------------------------------- keys
    def keys(self, body: dict) -> dict:
        plan, env, problem = self._plan()
        providers = load_models()["providers"]
        lists, saved = self.store.lists(), self.store.keys()
        resting, used = self.resting.now(), self.ledger.keys_since(day_start() - 29 * 86400)
        in_file = config.read_env_file()

        def describe(key) -> dict:
            found = [self.resting.state(d.id, resting) for d in plan.deployments if d.key_name == key.name]
            rest = min(found, key=lambda r: r[1]) if found and all(found) else None
            answers, last = used.get(key.name, (0, None))
            return {"id": key.id, "list": key.list_id, "prefix": key.prefix, "label": key.label, "end": key.hint,
                    "on": key.on, "answers": answers, "last": last,
                    "resting": {"reason": rest[0], "until": rest[1]} if rest else None}
        prefixes = [e["key"] for e in providers.values() if e.get("key")]
        return {
            "problem": problem,
            "warnings": plan.warnings,
            "lists": [asdict(entry) for entry in lists],
            "keys": [describe(k) for k in saved],
            "providers": [{"name": provider_title({"providers": providers}, name), "prefix": e.get("key") or "", "free": e.get("free") is True,
                           "link": e.get("link") or "", "models": [m.rsplit("/", 1)[-1] for m in e["models"]]}
                          for name, e in providers.items()],
            "env_file": {"path": str(config.env_file()),
                         "count": sum(len(find_keys(p, in_file)) for p in prefixes)
                         + sum(bool(in_file.get(name, "").strip()) for name in SHARED)},
        }

    async def add_key(self, body: dict) -> dict:
        prefix = _text(body, "prefix", 100)
        known = [e.get("key") for e in load_models()["providers"].values()]
        if prefix not in SHARED and prefix not in known:
            raise Rejected("Unknown provider.")
        list_id = None if prefix in SHARED else _id(body, "list")
        value = _text(body, "value", 1000)
        if prefix == "DISCORD_TOKEN":
            self.store.check_format(value)
            if (await discord_check.check(value.strip()))["state"] == "refused":
                raise Rejected(discord_check.REFUSED)
        self.store.add(prefix, value, list_id, str(body.get("label") or ""))
        return self.keys({})

    async def check_discord(self, body: dict) -> dict:
        """The saved token, or the one in .env."""
        token = self._plan()[1].get("DISCORD_TOKEN", "").strip()
        return await discord_check.check(token) if token else {"state": "none"}

    def remove_key(self, body: dict) -> dict:
        self.store.remove(_id(body))
        return self.keys({})

    def switch_key(self, body: dict) -> dict:
        self.store.switch(_id(body), body.get("on") is True)
        return self.keys({})

    def retry_key(self, body: dict) -> dict:
        key = next((k for k in self.store.keys() if k.id == _id(body)), None)
        if key is None:
            raise Rejected("That key no longer exists.")
        self.resting.forget(key.name)
        return self.keys({})

    def import_keys(self, body: dict) -> dict:
        prefixes = [e["key"] for e in load_models()["providers"].values() if e.get("key")]
        self.store.move_from_env_file(prefixes)
        return self.keys({})

    def add_list(self, body: dict) -> dict:
        self.store.add_list(_text(body, "name", 200))
        return self.keys({})

    def edit_list(self, body: dict) -> dict:
        self.store.edit_list(_id(body), _text(body, "name", 200), str(body.get("mode")))
        return self.keys({})

    def use_list(self, body: dict) -> dict:
        self.store.use_list(_id(body))
        return self.keys({})

    def remove_list(self, body: dict) -> dict:
        self.store.remove_list(_id(body))
        return self.keys({})

    # --------------------------------------------------------------- spending
    def spending(self, body: dict) -> dict:
        settings, raw = Settings.load(), load_models()
        limits, today = paid_limits(raw), day_start()
        free_only = self.store.active().mode == "free_only"
        # a free-only list turns paid use off without changing the saved limit
        daily = settings.paid_daily_limit_usd if settings.paid_daily_limit_usd is not None else limits.daily_usd

        days = {day: {"day": day, "free": 0, "paid": 0, "usd": 0.0} for day in _days(30)}
        for ts, free, usd in self.ledger.calls_since(today - 30 * 86400):
            if entry := days.get(_day(ts)):
                entry["free" if free else "paid"] += 1
                entry["usd"] += 0 if free else usd

        def usage(since: float) -> list[dict]:
            return [{**asdict(r), "title": provider_title(raw, r.provider)} for r in self.ledger.rows_since(since)]
        return {
            "daily": daily, "monthly": limits.monthly_usd, "free_only": free_only,
            "today": self.ledger.paid_since(today), "month": self.ledger.paid_since(month_start()),
            "days": list(days.values()),
            "usage": {"today": usage(today), "month": usage(today - 29 * 86400)},
        }

    def save_spending(self, body: dict) -> dict:
        settings = Settings.load()
        settings.paid_daily_limit_usd = _number(body, "daily", 0, 1000)
        settings.paid_monthly_limit_usd = _number(body, "monthly", 0, 10000)
        settings.save()
        return self.spending({})

    # ----------------------------------------------------------------- people
    def people(self, body: dict) -> dict:
        return {**asdict(self.limiter.config()), "now": time.time(), "list": [
            {"id": uid, "name": name, "windows": [asdict(w) for w in windows]}
            for uid, name, windows in self.limiter.users()]}

    def save_people(self, body: dict) -> dict:
        settings = Settings.load()
        settings.user_limits = {
            "enabled": body.get("enabled") is True,
            "messages": _number(body, "messages", 1, 100000, whole=True),
            "window_hours": _number(body, "window_hours", 1, 168),
            "weekly_messages": _number(body, "weekly_messages", 1, 1000000, whole=True),
        }
        settings.save()
        return self.people({})

    def reset_people(self, body: dict) -> dict:
        if body.get("everyone") is True:
            self.limiter.reset()
        else:
            self.limiter.reset(_text(body, "id", 100))
        return self.people({})
