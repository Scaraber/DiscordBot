import asyncio
import os
import stat

from discordbot.chatlog import ChatLog
from discordbot.personas import PersonaStore
from discordbot.settings import Settings
from discordbot.status import keep_current, read_status
from tests.test_turn import make_env, make_orchestrator


async def test_turns_are_kept_only_as_long_as_wanted(tmp_path):
    orch, _, _ = make_orchestrator(tmp_path)
    orch.chats = ChatLog()
    await orch.handle(make_env("100%_sure?"))
    chat, = orch.chats.conversations()
    assert chat["user_name"] == "Nemo" and chat["text"] == "100%_sure?"
    message, = orch.chats.messages(chat["id"])
    assert message["ok"] and message["reply"]                       # the mock answers with its whole prompt
    assert message["text"] == "100%_sure?"                          # other people's messages are not kept
    assert len(orch.chats.conversations("0%_s")) == 1 and orch.chats.conversations("0%x") == []

    settings = Settings.load()
    settings.chat_days = 0
    settings.save()
    await orch.handle(make_env("off the record"))
    assert orch.chats.conversations() == []


def test_pages_and_deleting(tmp_path):
    chats = ChatLog()
    chats.conversations()
    if os.name != "nt":
        assert stat.S_IMODE(chats.path.stat().st_mode) == 0o600
    for n in range(5):
        chats.add(conversation="a", title="#a", user_id="1", user_name="N", text=str(n), persona="p", reply="", ok=True, keep_days=9)
    chats.add(conversation="b", title="#b", user_id="1", user_name="N", text="x", persona="p", reply="", ok=True, keep_days=9)
    page = chats.messages("a", limit=2)
    assert [m["text"] for m in page] == ["3", "4"]
    assert [m["text"] for m in chats.messages("a", before=page[0]["id"], limit=2)] == ["1", "2"]
    chats.delete("a")
    assert [c["id"] for c in chats.conversations()] == ["b"]
    chats.delete()
    assert chats.conversations() == []


async def test_idle_conversations_close_and_busy_ones_stay(tmp_path):
    orch, kernel, sessions = make_orchestrator(tmp_path)
    await orch.handle(make_env(convo="a"))
    await orch.handle(make_env(convo="b"))
    assert await sessions.close_when_idle(30) == 0
    for name in "ab":
        sessions.handle_for(name).last_used -= 31 * 60
    async with sessions.handle_for("a").lock:
        assert await asyncio.wait_for(sessions.close_when_idle(30), 1) == 1
    await orch.handle(make_env(convo="b"))
    assert kernel.opened.count("b") == 2


async def test_status_shows_while_running_and_new_skills_load(tmp_path, monkeypatch):
    monkeypatch.setattr("discordbot.status.EVERY", 0.02)
    reloads = []

    async def reload():
        reloads.append(1)

    async def close():
        pass
    folder = tmp_path / "live"
    task = asyncio.create_task(keep_current(lambda: {"name": "Pip"}, folder, reload, close))
    await asyncio.sleep(0.01)
    assert read_status()["name"] == "Pip"
    (folder / "chess").mkdir(parents=True)
    (folder / "chess" / "SKILL.md").write_text("x")
    await asyncio.sleep(0.1)
    assert reloads == [1]
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert read_status() == {}


def test_persona_versions_and_removal(tmp_path):
    store = PersonaStore(tmp_path)
    for n in range(12):
        store.save("Grumpy Wizard", "d", f"text {n}")
    assert [n for n, _ in store.versions("grumpy-wizard")][:2] == [11, 10]
    assert store.remove("grumpy-wizard") and store.list_names() == []
    assert store.versions("grumpy-wizard")[0][1].prompt == "text 11"
