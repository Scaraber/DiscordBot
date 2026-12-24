import json
import os
import stat

import pytest
from aiohttp.test_utils import TestClient, TestServer

from discordbot import config
from discordbot.admin.server import AdminServer
from discordbot.settings import Settings

KEY = "AIza-test-key-000000001234"


@pytest.fixture
async def page(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path / "repo")
    (tmp_path / "repo").mkdir()
    (tmp_path / "repo" / ".env").write_text("# mine\nDISCORD_TOKEN=discord-secret\nGROQ_API_KEY=\nGOOGLE_API_KEY=old-google-key\n")
    admin = AdminServer(config.UserLimitsConfig())
    client = TestClient(TestServer(admin.app))
    await client.start_server()
    admin.port = client.port
    client.admin = admin
    origin = f"http://127.0.0.1:{client.port}"

    async def post(path, body=None, **headers):
        base = {"Origin": origin, "X-Session": admin.session or ""}
        merged = {k: v for k, v in {**base, **headers}.items() if v is not None}
        response = await client.post(path, json=body or {}, headers=merged)
        return response.status, await response.json()
    client.call = post
    yield client
    await client.close()


async def sign_in(page):
    status, data = await page.call("/api/login", {"code": page.admin.code})
    assert status == 200 and data["session"] == page.admin.session


async def test_nothing_works_without_signing_in(page):
    paths = [r.resource.canonical for r in page.admin.app.router.routes() if r.method == "POST"]
    assert len(paths) == 9
    for path in paths:
        for session in ("", "wrong", "ü"):
            assert (await page.call(path, {"code": "x"}, **{"X-Session": session.encode().decode("latin-1")}))[0] == 401
    assert (await page.get("/api/state")).status == 405


async def test_link_works_once_and_guessing_stops_the_page(page):
    code = page.admin.code
    await sign_in(page)
    assert (await page.call("/api/login", {"code": code}))[0] == 401
    assert (await page.call("/api/login", {"code": "None"}))[0] == 401
    assert (await page.call("/api/state"))[0] == 200          # still signed in

    fresh = page.admin
    fresh.session, fresh.code, fresh.wrong_codes = None, "secret", 0
    for _ in range(5):
        await page.call("/api/login", {"code": "guess"})
    assert fresh.stopped.is_set()


async def test_other_sites_are_refused(page):
    await sign_in(page)
    for origin in ("https://evil.example", "null", None, f"http://localhost:{page.port}"):
        assert (await page.call("/api/state", Origin=origin))[0] == 403
    evil = f"evil.example:{page.port}"                        # DNS rebinding
    assert (await page.call("/api/state", Host=evil, Origin=f"http://{evil}"))[0] == 403
    assert (await page.get("/", headers={"Host": evil})).status == 403
    tunnel = f"localhost:{page.port}"
    assert (await page.call("/api/state", Host=tunnel, Origin=f"http://{tunnel}"))[0] == 200


async def test_pages_forbid_foreign_scripts_and_framing(page):
    for path in ("/", "/app.js", "/style.css", "/nope"):
        response = await page.get(path)
        policy = response.headers["Content-Security-Policy"]
        assert "default-src 'none'" in policy and "frame-ancestors 'none'" in policy and "unsafe" not in policy
        assert response.headers["Cache-Control"] == "no-store"


async def test_add_switch_and_remove_keys(page):
    await sign_in(page)
    private = config.PRIVATE_ENV_FILE
    status, data = await page.call("/api/keys/add", {"provider": "google", "value": f" {KEY}\n"})
    assert status == 200
    text = json.dumps(data)
    assert KEY not in text and "old-google-key" not in text and "discord-secret" not in text
    google = next(p for p in data["providers"] if p["name"] == "google")
    assert [(k["name"], k["end"]) for k in google["keys"]] == [("GOOGLE_API_KEY", "-key"), ("GOOGLE_API_KEY_1", "1234")]
    if os.name != "nt":
        assert stat.S_IMODE(private.stat().st_mode) == 0o600
    lines = private.read_text().splitlines()
    assert "# mine" in lines and "DISCORD_TOKEN=discord-secret" in lines    # moved over from the project folder

    await page.call("/api/keys/add", {"provider": "groq", "value": "gsk_abcdefgh"})
    assert private.read_text().count("GROQ_API_KEY") == 1                   # fills the empty line
    _, data = await page.call("/api/keys/switch", {"name": "GOOGLE_API_KEY", "on": False})
    assert Settings.load().off_keys == ["GOOGLE_API_KEY"]
    await page.call("/api/keys/remove", {"name": "GOOGLE_API_KEY"})
    assert "old-google-key" not in private.read_text() and KEY in private.read_text()
    assert Settings.load().off_keys == []


async def test_bad_input_changes_nothing(page):
    await sign_in(page)
    for value in ("", "short", "abcdefgh\nDISCORD_TOKEN=x", "abc defgh", "${DISCORD_TOKEN}", "a" * 501, "old-google-key"):
        assert (await page.call("/api/keys/add", {"provider": "google", "value": value}))[0] == 400
    assert (await page.call("/api/keys/add", {"provider": "nope", "value": KEY}))[0] == 400
    for name in ("DISCORD_TOKEN", "PATH", "GROQ_API_KEY_9", "", None):
        assert (await page.call("/api/keys/remove", {"name": name}))[0] == 400
        assert (await page.call("/api/keys/switch", {"name": name, "on": False}))[0] == 400
    for bad in (-1, "5", None, True, 1e9):
        assert (await page.call("/api/spending", {"daily": bad, "monthly": 1}))[0] == 400
        assert (await page.call("/api/people", {"messages": bad, "window_hours": 5, "weekly_messages": 5}))[0] == 400
    assert not config.PRIVATE_ENV_FILE.exists() and Settings.load() == Settings()


async def test_limits_and_reset(page):
    await sign_in(page)
    _, data = await page.call("/api/spending", {"daily": 0.25, "monthly": 3})
    assert data["spending"] == {"daily": 0.25, "monthly": 3, "today": 0, "month": 0}
    page.admin.limiter.start("42", "<b>Nemo</b>")
    _, data = await page.call("/api/people", {"enabled": True, "messages": 10, "window_hours": 2, "weekly_messages": 50})
    assert data["people"]["messages"] == 10 and data["people"]["list"][0]["name"] == "<b>Nemo</b>"
    assert (await page.call("/api/people/reset"))[0] == 400
    _, data = await page.call("/api/people/reset", {"id": "42"})
    assert data["people"]["list"] == []


async def test_locking_ends_the_session(page):
    await sign_in(page)
    session = page.admin.session
    await page.call("/api/lock")
    assert page.admin.stopped.is_set()
    assert (await page.call("/api/state", **{"X-Session": session}))[0] == 401
