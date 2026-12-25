import json
import re

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from discordbot import config
from discordbot.admin.server import AdminServer
from discordbot.keystore import KeyStore
from discordbot.personas import PersonaStore
from discordbot.settings import Settings
from discordbot.skills import SkillStore

KEY = "AIza-test-key-000000001234"


@pytest.fixture
async def page(tmp_path):
    cfg = config.Config()
    cfg.personas_dir, cfg.skills_dir = tmp_path / "personas", tmp_path / "skills"
    PersonaStore(cfg.personas_dir).save(cfg.default_persona, "the default", "You are the default.")
    admin = AdminServer(cfg)
    client = TestClient(TestServer(admin.app))
    await client.start_server()
    admin.port = client.port
    client.admin = admin
    origin = f"http://127.0.0.1:{client.port}"

    async def post(path, body=None, **headers):
        base = {"Origin": origin, "X-Session": admin.session or ""}
        merged = {k: v for k, v in {**base, **headers}.items() if v is not None}
        response = await client.post(f"/api/{path}", json=body or {}, headers=merged)
        return response.status, await response.json()
    client.call = post
    yield client
    await client.close()


async def sign_in(page):
    status, data = await page.call("login", {"code": page.admin.code})
    assert status == 200 and data["session"] == page.admin.session


async def ok(page, path, **body):
    status, data = await page.call(path, body)
    assert status == 200, data
    return data


async def test_nothing_works_without_signing_in(page):
    paths = [r.resource.canonical.removeprefix("/api/") for r in page.admin.app.router.routes() if r.method == "POST"]
    assert len(paths) == len(page.admin.api.actions) + 2
    for path in paths:
        for session in ("", "wrong", "ü"):
            assert (await page.call(path, {"code": "x"}, **{"X-Session": session.encode().decode("latin-1")}))[0] == 401
    assert (await page.get("/api/overview")).status == 405


async def test_link_works_once_and_guessing_stops_the_app(page):
    code = page.admin.code
    await sign_in(page)
    assert (await page.call("login", {"code": code}))[0] == 401
    assert (await page.call("login", {"code": "None"}))[0] == 401
    await ok(page, "overview")                                # still signed in

    fresh = page.admin
    fresh.session, fresh.code, fresh.wrong_codes = None, "secret", 0
    for _ in range(5):
        await page.call("login", {"code": "guess"})
    assert fresh.stopped.is_set()


async def test_other_sites_are_refused(page):
    await sign_in(page)
    for origin in ("https://evil.example", "null", None, f"http://localhost:{page.port}"):
        assert (await page.call("overview", Origin=origin))[0] == 403
    evil = f"evil.example:{page.port}"                        # DNS rebinding
    assert (await page.call("overview", Host=evil, Origin=f"http://{evil}"))[0] == 403
    assert (await page.get("/", headers={"Host": evil})).status == 403
    tunnel = f"localhost:{page.port}"
    assert (await page.call("overview", Host=tunnel, Origin=f"http://{tunnel}"))[0] == 200


async def test_pages_forbid_foreign_scripts_and_framing(page):
    for path in ("/", "/app.js", "/theme.js", "/style.css", "/logo.svg", "/fonts/hanken.woff2", "/nope", "/%2e%2e/server.py"):
        response = await page.get(path)
        assert response.status == (404 if path in ("/nope", "/%2e%2e/server.py") else 200)
        policy = response.headers["Content-Security-Policy"]
        assert "default-src 'none'" in policy and "frame-ancestors 'none'" in policy and "unsafe" not in policy
        assert response.headers["Cache-Control"] == "no-store"
    assert (await page.get("/fonts/hanken.woff2")).content_type == "font/woff2"


async def test_every_file_the_pages_load_exists(page):
    """The app has no build step, so a wrong import would only show up in the browser."""
    for name, path in page.admin.files.items():
        if path.suffix in (".js", ".css", ".html"):
            for used in re.findall(r'(?:from "\./|url\("?/?|(?:src|href)="/)([\w./-]+\.\w+)', path.read_text("utf-8")):
                assert f"/{used}" in page.admin.files, f"{name} uses {used}"


async def test_works_before_any_key_exists_and_never_shows_one(page, discord):
    await sign_in(page)
    empty = await ok(page, "overview")
    assert empty["order"] == [] and not empty["discord_token"] and empty["status"] == {}
    seen = [await ok(page, "keys/add", prefix="GOOGLE_API_KEY", value=f" {KEY}\n", list=1, label="mine"),
            await ok(page, "keys/add", prefix="DISCORD_TOKEN", value="discord-token-value")]
    seen += [await ok(page, name) for name in ("overview", "keys", "spending", "people", "prompt", "chats", "skills")]
    assert KEY not in json.dumps(seen) and "discord-token-value" not in json.dumps(seen)
    assert seen[2]["order"][0]["title"] == "Google" and seen[2]["discord_token"]
    key = seen[0]["keys"][0]
    assert key["end"] == "1234"
    await ok(page, "keys/switch", id=key["id"], on=False)
    assert (await ok(page, "overview"))["order"] == []
    await ok(page, "keys/remove", id=key["id"])
    assert set(KeyStore().load()) == {"DISCORD_TOKEN"}


@pytest.fixture
async def discord(monkeypatch):
    """Stands in for Discord. Answers with `reply`, and notes the tokens it was given."""
    async def me(request):
        server.asked.append(request.headers["Authorization"])
        return web.json_response(server.reply[1], status=server.reply[0])
    app = web.Application()
    app.add_routes([web.get("/me", me)])
    server = TestServer(app)
    server.asked, server.reply = [], (200, {"id": "77", "name": "App", "bot": {"username": "Pip"}, "flags": 0,
                                            "approximate_guild_count": 0})
    await server.start_server()
    monkeypatch.setattr("discordbot.admin.discord_check.URL", str(server.make_url("/me")))
    yield server
    await server.close()


async def test_discord_token_is_checked_when_added(page, discord):
    await sign_in(page)
    assert await ok(page, "keys/discord") == {"state": "none"} and discord.asked == []
    await ok(page, "keys/add", prefix="DISCORD_TOKEN", value=" good-token-value\n")
    assert discord.asked == ["Bot good-token-value"]
    found = await ok(page, "keys/discord")
    assert (found["state"], found["name"], found["servers"]) == ("works", "Pip", 0)
    assert found["missing"] == ["Server Members Intent", "Message Content Intent"]
    assert "client_id=77&" in found["invite"] and found["settings"].endswith("/77/bot")
    for flags in (1 << 15 | 1 << 19, 1 << 14 | 1 << 18):            # small and large bots
        discord.reply[1]["flags"] = flags
        assert (await ok(page, "keys/discord"))["missing"] == []

    discord.reply = (401, {"message": "401: Unauthorized"})
    status, data = await page.call("keys/add", {"prefix": "DISCORD_TOKEN", "value": "wrong-token-value"})
    assert status == 400 and "doesn't accept" in data["error"]
    assert KeyStore().load() == {"DISCORD_TOKEN": "good-token-value"}      # the working one stays
    assert (await ok(page, "keys/discord"))["state"] == "refused"          # it was reset since

    asked = len(discord.asked)
    assert (await page.call("keys/add", {"prefix": "DISCORD_TOKEN", "value": "two words"}))[0] == 400
    assert len(discord.asked) == asked


async def test_token_is_saved_when_discord_gives_no_answer(page, discord):
    await sign_in(page)
    for number, reply in enumerate([(503, {}), (429, {}), (200, []), (200, {"id": "x"})]):
        discord.reply = reply
        await ok(page, "keys/add", prefix="DISCORD_TOKEN", value=f"token-value-{number}")
        assert (await ok(page, "keys/discord"))["state"] == "unknown"
    await discord.close()
    await ok(page, "keys/add", prefix="DISCORD_TOKEN", value="token-value-offline")
    assert KeyStore().load() == {"DISCORD_TOKEN": "token-value-offline"}


async def test_bad_input_changes_nothing(page):
    await sign_in(page)
    for body in ({"prefix": "NOPE", "value": KEY, "list": 1}, {"prefix": "GOOGLE_API_KEY", "value": KEY},
                 {"prefix": "GOOGLE_API_KEY", "value": 5, "list": 1}, {"prefix": "PATH", "value": KEY, "list": 1}):
        assert (await page.call("keys/add", body))[0] == 400
    for bad in (-1, "5", None, True, 1e9):
        assert (await page.call("spending/save", {"daily": bad, "monthly": 1}))[0] == 400
        assert (await page.call("people/save", {"messages": bad, "window_hours": 5, "weekly_messages": 5}))[0] == 400
        assert (await page.call("keys/remove", {"id": bad}))[0] == 400
    for name in ("../../etc", "/etc/passwd", "..", "", None, 5):
        for path in ("personas/open", "personas/remove", "personas/default", "skills/open"):
            assert (await page.call(path, {"name": name}))[0] == 400
        for change in ("approve", "reject", "off", "live"):
            assert (await page.call("skills/change", {"name": name, "change": change}))[0] == 400
    assert KeyStore().keys() == [] and Settings.load() == Settings()


async def test_a_free_only_list_keeps_the_saved_spending_limit(page):
    await sign_in(page)
    await ok(page, "spending/save", daily=0.25, monthly=3)
    await ok(page, "lists/edit", id=1, name="Main", mode="free_only")
    spending = await ok(page, "spending")
    assert spending["free_only"] and (spending["daily"], spending["monthly"]) == (0.25, 3)


async def test_personalities_and_prompt(page):
    await sign_in(page)
    new = {"name": "Grumpy Wizard", "description": "sighs", "prompt": "You sigh.", "new": True}
    assert (await ok(page, "personas/save", **new))["name"] == "grumpy-wizard"
    assert (await page.call("personas/save", new))[0] == 400                    # would overwrite
    await ok(page, "personas/save", **{**new, "new": False, "name": "grumpy-wizard", "prompt": "You sigh loudly."})
    await ok(page, "personas/default", name="grumpy-wizard")
    assert (await page.call("personas/remove", {"name": "grumpy-wizard"}))[0] == 400     # the default stays
    shown = await ok(page, "prompt/save", house_rules="No spoilers.", max_reply_chars=300)
    text = "".join(p["text"] for p in shown["parts"])
    assert shown["name"] == "grumpy-wizard" and "You sigh loudly." in text and "No spoilers." in text and "300" in text
    assert [v["prompt"] for v in (await ok(page, "personas/open", name="grumpy-wizard"))["versions"]] == ["You sigh."]


async def test_skills_need_the_owner(page):
    await sign_in(page)
    skills: SkillStore = page.admin.api.skills
    skills.create_pending("chess", "openings", "Name the opening.")
    chess = {"name": "chess", "description": "openings"}
    assert (await ok(page, "shell"))["pending"] == 1
    assert "Name the opening." in (await ok(page, "skills/open", name="chess"))["text"]
    assert await ok(page, "skills/change", name="chess", change="approve") == {"live": [chess], "pending": []}
    assert await ok(page, "skills/change", name="chess", change="off") == {"live": [], "pending": [chess]}


async def test_people_limits_and_reset(page):
    await sign_in(page)
    page.admin.api.limiter.start("42", "<b>Nemo</b>")
    people = await ok(page, "people/save", enabled=True, messages=10, window_hours=2, weekly_messages=50)
    assert people["messages"] == 10 and people["list"][0]["name"] == "<b>Nemo</b>"
    assert (await page.call("people/reset"))[0] == 400
    assert (await ok(page, "people/reset", id="42"))["list"] == []


async def test_locking_ends_the_session(page):
    await sign_in(page)
    session = page.admin.session
    await page.call("lock")
    assert page.admin.stopped.is_set()
    assert (await page.call("overview", **{"X-Session": session}))[0] == 401


async def test_spending_shows_every_day_and_who_paid(page):
    await sign_in(page)
    ledger = page.admin.api.ledger
    ledger.record("google|m|K", free=True, ok=True, list_usd=0.5)
    ledger.record("dear|m|K", free=False, ok=True, list_usd=0.02)
    days = (await ok(page, "spending"))["days"]
    assert len(days) == 30 and [d for d in days if d["free"] or d["paid"]] == days[-1:]
    assert (days[-1]["free"], days[-1]["paid"], days[-1]["usd"]) == (1, 1, 0.02)
