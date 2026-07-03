"""End-to-end (envelope -> actions) with the mock kernel: proves the full
passthrough path without Discord or the Claude CLI.
"""
import pytest

from src.bus import EventBus
from src.config import Config
from src.gateway.envelope import ContextMessage, MessageEnvelope
from src.kernel.mock_adapter import MockKernel
from src.orchestrator.actions import SayAction
from src.orchestrator.core import Orchestrator
from src.services.memory.provider import NullMemory
from src.services.personas.store import PersonaStore
from src.sessions.manager import SessionManager

ALL = ("text", "embed", "poll", "image", "reaction", "mention", "thread")


def make_env(content="hi bot", convo="discord:1:2", user="42"):
    return MessageEnvelope(
        channel="discord",
        conversation_id=convo,
        user_id=user,
        user_display="Nemo",
        content=content,
        reply_chain=[ContextMessage("Alice", "7", "earlier message")],
        recent_messages=[ContextMessage("Bob", "8", "unrelated chatter")],
        capabilities=ALL,
    )


def make_orchestrator(tmp_path, kernel=None):
    cfg = Config()
    cfg.personas_dir = tmp_path / "personas"
    kernel = kernel or MockKernel()
    sessions = SessionManager(kernel, cfg)
    orch = Orchestrator(kernel, sessions, PersonaStore(cfg.personas_dir), NullMemory(), EventBus(), cfg)
    return orch, kernel, sessions


@pytest.mark.asyncio
async def test_full_turn_returns_say(tmp_path):
    orch, kernel, _ = make_orchestrator(tmp_path)
    actions = await orch.handle(make_env())
    assert len(actions) == 1 and isinstance(actions[0], SayAction)
    # context passthrough: chain + recent + current all reached the kernel
    _, prompt = kernel.sent[0]
    assert "earlier message" in prompt
    assert "unrelated chatter" in prompt
    assert "hi bot" in prompt
    assert "<@42>" in prompt              # ids available for tagging


@pytest.mark.asyncio
async def test_session_reuse_and_persona_hotswap(tmp_path):
    orch, kernel, sessions = make_orchestrator(tmp_path)
    convo = "discord:1:2"
    await orch.handle(make_env(convo=convo))
    await orch.handle(make_env(content="second", convo=convo))
    assert kernel.opened.count(convo) == 1          # session reused

    orch.personas.save("pirate", "arr", "You are a pirate.")
    sessions.set_persona(convo, "pirate")
    await orch.handle(make_env(content="third", convo=convo))
    assert kernel.opened.count(convo) == 2          # reopened with new prompt
    assert "pirate" in kernel.closed or convo in kernel.closed


@pytest.mark.asyncio
async def test_rate_limit_kicks_in(tmp_path):
    orch, kernel, _ = make_orchestrator(tmp_path)
    orch.cfg.rate_limit.user_messages = 2
    orch.sessions.rate_limiter.max_events = 2
    for _ in range(2):
        await orch.handle(make_env())
    actions = await orch.handle(make_env())
    assert isinstance(actions[0], SayAction) and "fast" in actions[0].text
    assert len(kernel.sent) == 2                    # third never hit the kernel


@pytest.mark.asyncio
async def test_kernel_error_yields_humanized_hint(tmp_path):
    class ErrorKernel(MockKernel):
        async def send(self, session, prompt):
            from src.kernel.port import KernelEvent
            yield KernelEvent("error", text="ClientConnectorError: connection refused :4000")

    orch, _, _ = make_orchestrator(tmp_path, kernel=ErrorKernel())
    actions = await orch.handle(make_env())
    assert len(actions) == 1 and "proxy" in actions[0].text.lower()
