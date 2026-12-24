"""Admin page for keys, spending limits and per-person limits.

    python -m src.main --admin

Security, in short:
  - A separate process that runs only while you need it, and stops when idle.
  - Listens on 127.0.0.1 only. On a server, reach it through an SSH tunnel.
  - Each start makes a one-time sign-in link. It stops working once used.
  - The session lives in the page and is sent as a header, not a cookie, so other
    sites can't make requests with it. Host and Origin are checked as well.
  - Keys go in but never come out: the page only sees the last four characters.
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import secrets
import sys
import time
import webbrowser
from dataclasses import asdict
from pathlib import Path

from aiohttp import web

from .. import config
from ..limits import UserLimiter
from ..models import ModelsConfigError, build_plan, find_keys, load_models, paid_limits
from ..settings import Settings, write_private
from ..usage import UsageLedger, day_start, month_start
from . import env_file

log = logging.getLogger(__name__)

PORT = 4100
IDLE_SECONDS = 15 * 60
MAX_WRONG_CODES = 5
STATIC = Path(__file__).parent / "static"
FILES = {"/": ("page.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                               "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def _error(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)


def _number(body: dict, name: str, low: float, high: float, whole: bool = False) -> float:
    value = body.get(name)
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) \
            or not low <= value <= high or (whole and value != int(value)):
        raise env_file.KeyRejected(f"Enter a {'whole ' if whole else ''}number from {low:g} to {high:g}.")
    return int(value) if whole else float(value)


class AdminServer:
    def __init__(self, user_defaults=None, port: int = PORT, ledger: UsageLedger | None = None,
                 limiter: UserLimiter | None = None) -> None:
        self.port = port
        self.ledger = ledger or UsageLedger()
        self.limiter = limiter or UserLimiter(user_defaults)
        self.code: str | None = secrets.token_urlsafe(32)
        self.session: str | None = None
        self.wrong_codes = 0
        self.last_used = time.monotonic()
        self.stopped = asyncio.Event()
        self.app = web.Application(middlewares=[self._guard], client_max_size=16 * 1024)
        self.app.add_routes(
            [web.get(path, self._file) for path in FILES] + [
                web.post("/api/login", self._login),
                web.post("/api/state", self._state),
                web.post("/api/keys/add", self._add_key),
                web.post("/api/keys/remove", self._remove_key),
                web.post("/api/keys/switch", self._switch_key),
                web.post("/api/spending", self._spending),
                web.post("/api/people", self._people),
                web.post("/api/people/reset", self._reset),
                web.post("/api/lock", self._lock),
            ])

    @property
    def link(self) -> str:
        return f"http://127.0.0.1:{self.port}/#{self.code}"

    # ------------------------------------------------------------- protection
    @web.middleware
    async def _guard(self, request: web.Request, handler) -> web.StreamResponse:
        try:
            response = self._refuse(request) or await handler(request)
        except web.HTTPException as exc:
            response = _error(exc.status, exc.reason)
        except env_file.KeyRejected as exc:
            response = _error(400, str(exc))
        except ModelsConfigError as exc:
            response = _error(500, f"config/models.yaml: {exc}")
        except Exception:  # noqa: BLE001 — details go to the log, not to the page
            log.exception("admin request failed")
            response = _error(500, "Something went wrong. The terminal shows the details.")
        response.headers.update(HEADERS)
        return response

    def _refuse(self, request: web.Request) -> web.Response | None:
        hosts = (f"127.0.0.1:{self.port}", f"localhost:{self.port}")
        if request.headers.get("Host") not in hosts:           # another site pointing its name at us
            return _error(403, "Open this page at 127.0.0.1.")
        if request.method == "GET":
            return None
        if request.headers.get("Origin") != f"http://{request.headers['Host']}":
            return _error(403, "Request from another site refused.")
        if request.content_type != "application/json":
            return _error(415, "Expected JSON.")
        if request.path == "/api/login":
            return None
        given = request.headers.get("X-Session", "")
        if not self.session or not secrets.compare_digest(given.encode(), self.session.encode()):
            return _error(401, "Signed out. Start the admin page again for a new link.")
        self.last_used = time.monotonic()
        return None

    async def _body(self, request: web.Request) -> dict:
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise env_file.KeyRejected("Expected a JSON object.")
        return body

    # ---------------------------------------------------------------- sign-in
    async def _file(self, request: web.Request) -> web.Response:
        name, kind = FILES[request.path]
        return web.Response(text=(STATIC / name).read_text(encoding="utf-8"), content_type=kind)

    async def _login(self, request: web.Request) -> web.Response:
        code = str((await self._body(request)).get("code", ""))
        if not self.code or not secrets.compare_digest(code.encode(), self.code.encode()):
            self.wrong_codes += 1
            if self.wrong_codes >= MAX_WRONG_CODES and self.session is None:
                log.warning("too many wrong sign-in codes: stopping")
                self.stopped.set()
            return _error(401, "This sign-in link was already used or is wrong. "
                               "Start the admin page again for a new link.")
        self.code = None
        self.session = secrets.token_urlsafe(32)
        self.last_used = time.monotonic()
        _link_file().unlink(missing_ok=True)
        return web.json_response({"session": self.session})

    async def _lock(self, request: web.Request) -> web.Response:
        self.session = None
        self.stopped.set()
        return web.json_response({})

    # ------------------------------------------------------------------- data
    async def _state(self, request: web.Request) -> web.Response:
        raw, env, settings = load_models(), env_file.read_env(), Settings.load()
        plan, limits = build_plan(raw, env), paid_limits(raw)
        providers = []
        for name, entry in raw["providers"].items():
            keys = [{"name": k, "end": env[k].strip()[-4:], "on": k not in settings.off_keys}
                    for k in find_keys(entry["key"], env)] if entry.get("key") else []
            providers.append({
                "name": name, "free": entry.get("free") is True, "needs_key": bool(entry.get("key")),
                "link": entry.get("link") or "", "keys": keys,
                "models": [m.rsplit("/", 1)[-1] for m in entry["models"]],
            })
        today, month = day_start(), month_start()
        return web.json_response({
            "providers": providers,
            "order": plan.summary(),
            "warnings": plan.warnings,
            "key_file": str(config.env_file()),
            "old_key_file": str(config.REPO_ROOT / ".env")
                            if config.PRIVATE_ENV_FILE.exists() and (config.REPO_ROOT / ".env").exists() else "",
            "spending": {"daily": limits.daily_usd, "monthly": limits.monthly_usd,
                         "today": self.ledger.paid_since(today), "month": self.ledger.paid_since(month)},
            "usage": {"today": [asdict(r) for r in self.ledger.rows_since(today)],
                      "month": [asdict(r) for r in self.ledger.rows_since(today - 29 * 86400)]},
            "people": {**asdict(self.limiter.config()), "list": [
                {"id": uid, "name": name, "windows": [asdict(w) for w in windows]}
                for uid, name, windows in self.limiter.users()]},
        })

    def _known_key(self, body: dict) -> str:
        name = str(body.get("name", ""))
        prefixes = [e["key"] for e in load_models()["providers"].values() if e.get("key")]
        if not env_file.is_provider_key(name, prefixes, env_file.read_env()):
            raise env_file.KeyRejected("There is no such key.")
        return name

    async def _add_key(self, request: web.Request) -> web.Response:
        body = await self._body(request)
        entry = load_models()["providers"].get(str(body.get("provider", ""))) or {}
        if not entry.get("key"):
            raise env_file.KeyRejected("Unknown provider.")
        name = env_file.add_key(entry["key"], str(body.get("value", "")))
        self._set_off(name, off=False)
        log.info("key added: %s", name)
        return await self._state(request)

    async def _remove_key(self, request: web.Request) -> web.Response:
        name = self._known_key(await self._body(request))
        env_file.remove_key(name)
        self._set_off(name, off=False)
        log.info("key removed: %s", name)
        return await self._state(request)

    async def _switch_key(self, request: web.Request) -> web.Response:
        body = await self._body(request)
        self._set_off(self._known_key(body), off=body.get("on") is not True)
        return await self._state(request)

    @staticmethod
    def _set_off(name: str, off: bool) -> None:
        settings = Settings.load()
        wanted = sorted({*settings.off_keys, name} if off else {*settings.off_keys} - {name})
        if wanted != settings.off_keys:
            settings.off_keys = wanted
            settings.save()

    async def _spending(self, request: web.Request) -> web.Response:
        body, settings = await self._body(request), Settings.load()
        settings.paid_daily_limit_usd = _number(body, "daily", 0, 1000)
        settings.paid_monthly_limit_usd = _number(body, "monthly", 0, 10000)
        settings.save()
        return await self._state(request)

    async def _people(self, request: web.Request) -> web.Response:
        body, settings = await self._body(request), Settings.load()
        settings.user_limits = {
            "enabled": body.get("enabled") is True,
            "messages": _number(body, "messages", 1, 100000, whole=True),
            "window_hours": _number(body, "window_hours", 1, 168),
            "weekly_messages": _number(body, "weekly_messages", 1, 1000000, whole=True),
        }
        settings.save()
        return await self._state(request)

    async def _reset(self, request: web.Request) -> web.Response:
        body = await self._body(request)
        if body.get("everyone") is True:
            self.limiter.reset()
        elif body.get("id"):
            self.limiter.reset(str(body["id"]))
        else:
            raise env_file.KeyRejected("Say whose limit to reset.")
        return await self._state(request)

    # ---------------------------------------------------------------- running
    async def run(self) -> None:
        runner = web.AppRunner(self.app, access_log=None)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", self.port).start()
            write_private(_link_file(), self.link + "\n")
            _announce(self.link, self.port)
            while not self.stopped.is_set():
                left = IDLE_SECONDS - (time.monotonic() - self.last_used)
                if left <= 0:
                    print("[admin] stopped after 15 minutes without use.")
                    break
                try:
                    await asyncio.wait_for(self.stopped.wait(), left)
                except TimeoutError:
                    pass
            await asyncio.sleep(0.3)               # let the last answer go out
        finally:
            _link_file().unlink(missing_ok=True)
            await runner.cleanup()


def _link_file() -> Path:
    return config.PRIVATE_ENV_FILE.parent / "admin-link.txt"


def _announce(link: str, port: int) -> None:
    print(f"\n[admin] Open this link. It works once:\n\n  {link}\n\n"
          f"  On a server, first run this on your own PC:  ssh -L {port}:127.0.0.1:{port} you@your-server\n"
          "  Press Ctrl+C here when you are done.\n", flush=True)
    if os.name == "nt" or sys.platform == "darwin" or os.getenv("DISPLAY"):
        webbrowser.open(link)


def run_admin(cfg) -> None:
    async def _main() -> None:
        await AdminServer(cfg.user_limits).run()
    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        print("\n[admin] stopped.")
    except OSError as exc:
        raise SystemExit(f"\n[admin] could not start on port {PORT}: {exc}\n"
                         "  Is the admin page already open in another terminal?") from None
