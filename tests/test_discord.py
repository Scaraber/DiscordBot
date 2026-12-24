"""Discord side without a connection: triggers, rendering, slash commands."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from discordbot.channels.discord.bot import DiscordAdapter
from discordbot.channels.discord.context import build_envelope
from discordbot.channels.discord.renderer import render
from discordbot.config import Config
from discordbot.kernel.mock import MockKernel
from discordbot.main import build_app
from discordbot.orchestrator.actions import PollAction, ReactAction, SayAction, ThreadAction


@pytest.fixture
async def adapter(tmp_path, monkeypatch):
    cfg = Config(personas_dir=tmp_path / "personas", skills_dir=tmp_path / "skillpack")
    monkeypatch.setattr("discordbot.main.build_kernel", lambda _: MockKernel())
    orchestrator = build_app(cfg)
    orchestrator.personas.save("pirate", "arr", "You are a pirate.")
    client = DiscordAdapter(orchestrator, cfg)
    client._connection.user = SimpleNamespace(id=1)
    return client


def make_message(**kw):
    message = MagicMock(spec=discord.Message, mentions=[], reference=None, attachments=[], content="hi",
                        clean_content="hi", created_at=discord.utils.utcnow())
    message.author = SimpleNamespace(id=42, display_name="Nemo", bot=False)
    message.guild = SimpleNamespace(id=7, me=SimpleNamespace(id=1))
    message.channel = MagicMock(id=9, send=AsyncMock())
    message.reply, message.add_reaction, message.create_thread = AsyncMock(), AsyncMock(), AsyncMock()
    for key, value in kw.items():
        setattr(message, key, value)
    return message


async def test_triggers(adapter):
    assert not await adapter._is_triggered(make_message())
    assert await adapter._is_triggered(make_message(mentions=[adapter.user]))
    assert await adapter._is_triggered(make_message(guild=None))
    replied = make_message(author=adapter.user)
    assert await adapter._is_triggered(make_message(reference=SimpleNamespace(resolved=replied)))


async def test_message_gets_a_reply(adapter):
    async def history(**_):
        old = make_message(content="earlier", clean_content="earlier")
        yield old

    message = make_message(mentions=[adapter.user])
    message.channel.history = history
    await adapter.on_message(message)
    text = message.reply.call_args.args[0]
    assert "earlier" in text and "Nemo (<@42>): hi" in text
    assert (await build_envelope(message, adapter.cfg)).conversation_id == "discord:7:9"


async def test_render_every_action():
    message = make_message()
    await render(
        [SayAction("a cat " + "x" * 2500), PollAction("Q?", ["a", "b"], multi=True),
         ReactAction("🔥"), ThreadAction("tangent")],
        message,
    )
    assert message.reply.call_args.args[0].startswith("a cat")
    sent = [c.kwargs for c in message.channel.send.call_args_list]
    poll = next(k["poll"] for k in sent if "poll" in k)
    assert poll.multiple and [a.text for a in poll.answers] == ["a", "b"]
    message.add_reaction.assert_awaited_once_with("🔥")
    message.create_thread.assert_awaited_once_with(name="tangent")


async def test_slash_commands(adapter):
    commands = {c.name: c for c in adapter.tree.get_commands()}
    assert set(commands) == {"persona", "skills", "usage", "health"}
    for command in commands.values():
        command.to_dict(adapter.tree)            # payload Discord receives on sync

    interaction = MagicMock(guild=SimpleNamespace(id=7), channel=SimpleNamespace(id=9))
    interaction.response.send_message, interaction.response.defer = AsyncMock(), AsyncMock()
    interaction.followup.send = AsyncMock()
    await commands["persona"].callback(interaction, "pirate")
    assert adapter.orchestrator.sessions.handle_for("discord:7:9").persona_name == "pirate"
    await commands["health"].callback(interaction)
    assert "kernel:" in interaction.response.send_message.call_args.args[0]

    adapter.orchestrator.skills.create_pending("dice", "roll", "roll dice")
    interaction.permissions = discord.Permissions.none()
    for action in ("approve", "reject"):
        await commands["skills"].callback(interaction, action, "dice")
        assert "Only server admins" in interaction.response.send_message.call_args.args[0]
    assert adapter.orchestrator.skills.list_pending() == ["dice"]
    await commands["skills"].callback(interaction)          # listing stays open to everyone
    assert "dice" in interaction.response.send_message.call_args.args[0]

    interaction.permissions = discord.Permissions(administrator=True)
    await commands["skills"].callback(interaction, "approve", "dice")
    interaction.response.defer.assert_awaited_once()
    assert "live now" in interaction.followup.send.call_args.args[0]
    assert adapter.orchestrator.skills.list_live() == ["dice"]
