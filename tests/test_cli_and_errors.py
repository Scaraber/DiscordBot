import pytest

from src.bus import EventBus
from src.config import Config
from src.errors import humanize
from src.gateway.adapters.cli.repl import CliAdapter
from src.kernel.mock_adapter import MockKernel
from src.orchestrator.core import Orchestrator
from src.services.memory.provider import NullMemory
from src.services.personas.store import PersonaStore
from src.sessions.manager import SessionManager


def make_cli(tmp_path):
    cfg = Config()
    cfg.personas_dir = tmp_path / "personas"
    kernel = MockKernel()
    sessions = SessionManager(kernel, cfg)
    orch = Orchestrator(kernel, sessions, PersonaStore(cfg.personas_dir), NullMemory(), EventBus(), cfg)
    return CliAdapter(orch, cfg), kernel


@pytest.mark.asyncio
async def test_cli_envelope_and_history(tmp_path):
    cli, kernel = make_cli(tmp_path)
    cli._remember(cli.user, "local", "first message", is_bot=False)
    env = cli._envelope("second message")
    assert env.channel == "cli"
    assert env.capabilities == ("text",)
    assert env.recent_messages[-1].content == "first message"

    actions = await cli.orchestrator.handle(env)
    assert actions and "[mock]" in actions[0].text
    _, prompt = kernel.sent[0]
    assert "first message" in prompt       # rolling context reaches the kernel


@pytest.mark.asyncio
async def test_cli_commands(tmp_path, capsys):
    cli, _ = make_cli(tmp_path)
    cli.orchestrator.personas.save("pirate", "arr", "You are a pirate.")
    assert await cli._command("/personas") is True
    assert await cli._command("/persona pirate") is True
    assert await cli._command("/health") is True
    assert await cli._command("not a command") is False
    out = capsys.readouterr().out
    assert "pirate" in out and "kernel=" in out
    handle = cli.orchestrator.sessions.handle_for("cli:local")
    assert handle.persona_name == "pirate"


def test_humanize_known_failures():
    assert "claude-agent-sdk" in humanize("CLINotFoundError: Claude Code not found")
    assert "rejected" in humanize("AuthenticationError: 401 invalid_api_key")
    assert "free quota" in humanize("RateLimitError: 429 quota exceeded")
    assert "proxy" in humanize("ClientConnectorError: connection refused localhost:4000")
    assert "kernel.model" in humanize("NotFoundError: model_not_found chat-defualt")
    assert "Unexpected failure" in humanize("some exotic explosion")


def test_preflight_needs_a_usable_model(monkeypatch):
    from src.models import load_models
    from src.preflight import PreflightError, check_models

    for entry in load_models()["providers"].values():
        monkeypatch.delenv(entry["key"], raising=False)
        monkeypatch.delenv(entry["key"] + "_1", raising=False)
        monkeypatch.delenv(entry["key"] + "_2", raising=False)
    with pytest.raises(PreflightError, match="no AI key"):
        check_models()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "paid-key")          # paid use is off by default
    with pytest.raises(PreflightError, match="spending limit is 0"):
        check_models()
    monkeypatch.setenv("GOOGLE_API_KEY_1", "free-key")
    assert any("anthropic" in w for w in check_models())


async def test_mock_mode_needs_no_keys(monkeypatch):
    from src.preflight import run_preflight

    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    cfg = Config()
    cfg.kernel.adapter, cfg.kernel.base_url = "mock", ""
    await run_preflight(cfg, "cli")
