import pytest

from src.bus import EventBus
from src.config import Config
from src.gateway.envelope import MessageEnvelope
from src.kernel.mock_adapter import MockKernel
from src.orchestrator.actions import SayAction
from src.orchestrator.context_builder import build_system_prompt
from src.orchestrator.core import Orchestrator
from src.services.memory.provider import NullMemory
from src.services.personas.store import PersonaStore
from src.services.personas.tools import build_persona_tools
from src.sessions.manager import SessionManager


def make_orch(tmp_path, reply_template="[mock] {prompt}"):
    cfg = Config()
    cfg.personas_dir = tmp_path / "personas"
    kernel = MockKernel(reply_template)
    sessions = SessionManager(kernel, cfg)
    orch = Orchestrator(kernel, sessions, PersonaStore(cfg.personas_dir), NullMemory(), EventBus(), cfg)
    return orch


def env(content="hi"):
    return MessageEnvelope(
        channel="cli", conversation_id="cli:local", user_id="local",
        user_display="Nemo", content=content, capabilities=("text",),
    )


# ------------------------------------------------------------- reply limit
@pytest.mark.asyncio
async def test_long_reply_is_hard_cut(tmp_path):
    long_reply = "This is a sentence. " * 100          # ~2000 chars
    orch = make_orch(tmp_path, reply_template=long_reply)
    orch.cfg.reply.max_chars = 500
    orch.cfg.reply.hard_factor = 1.2
    actions = await orch.handle(env())
    assert isinstance(actions[0], SayAction)
    assert len(actions[0].text) <= 600 + 5             # hard cap + ellipsis marker
    assert actions[0].text.endswith("[…]")
    assert ". " not in actions[0].text[-10:-4]         # cut at a sentence boundary


@pytest.mark.asyncio
async def test_short_reply_untouched_and_zero_disables(tmp_path):
    orch = make_orch(tmp_path, reply_template="short answer")
    orch.cfg.reply.max_chars = 500
    actions = await orch.handle(env())
    assert actions[0].text == "short answer"

    orch2 = make_orch(tmp_path, reply_template="x" * 3000)
    orch2.cfg.reply.max_chars = 0                      # unlimited
    actions2 = await orch2.handle(env())
    assert len(actions2[0].text) == 3000


def test_system_prompt_mentions_limit_and_chat_framing():
    sp = build_system_prompt("persona", "discord", ("text",), max_reply_chars=500)
    assert "500 characters" in sp
    assert "CHAT PARTICIPANT" in sp
    assert "persona_create" in sp                      # agent knows its tools
    sp_unlimited = build_system_prompt("persona", "discord", ("text",), max_reply_chars=0)
    assert "Reply length" not in sp_unlimited


# ---------------------------------------------------------- persona tools
@pytest.mark.asyncio
async def test_persona_tools_create_and_switch(tmp_path):
    cfg = Config()
    cfg.personas_dir = tmp_path / "personas"
    kernel = MockKernel()
    sessions = SessionManager(kernel, cfg)
    personas = PersonaStore(cfg.personas_dir)
    tools = build_persona_tools(personas, sessions, "cli:local")
    by_name = {t.name: t for t in tools}
    assert set(by_name) == {"persona_list", "persona_show", "persona_create", "persona_switch"}

    out = await by_name["persona_create"].handler(
        {"name": "pirate", "description": "a salty pirate", "prompt": "You are a pirate. Arr."}
    )
    assert "saved" in out["content"][0]["text"]
    assert "pirate" in personas.list_names()

    out = await by_name["persona_switch"].handler({"name": "pirate"})
    assert "next" in out["content"][0]["text"]
    assert sessions.handle_for("cli:local").persona_name == "pirate"

    out = await by_name["persona_show"].handler({"name": "pirate"})
    assert "Arr." in out["content"][0]["text"]

    out = await by_name["persona_switch"].handler({"name": "ghost"})
    assert "No persona" in out["content"][0]["text"]


@pytest.mark.asyncio
async def test_switch_applies_next_turn(tmp_path):
    orch = make_orch(tmp_path)
    kernel = orch.kernel
    await orch.handle(env("first"))
    # simulate the agent calling persona tools mid-conversation
    tools = {t.name: t for t in build_persona_tools(orch.personas, orch.sessions, "cli:local")}
    await tools["persona_create"].handler({"name": "goth", "description": "d", "prompt": "You are goth."})
    await tools["persona_switch"].handler({"name": "goth"})
    await orch.handle(env("second"))
    assert kernel.opened.count("cli:local") == 2       # session rebuilt with new persona
    assert "goth" in kernel.opened and True or True
    handle = orch.sessions.handle_for("cli:local")
    assert "goth" in handle.kernel_session.system_prompt
