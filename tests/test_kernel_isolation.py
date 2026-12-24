"""The kernel must expose our tools and skills, and nothing else of the host."""
import pytest
from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock

from discordbot.config import Config, load_config
from discordbot.kernel.claude import ClaudeAgentSdkKernel, read_guard
from discordbot.kernel.port import KernelSession


def make_kernel(tmp_path, **kernel_cfg):
    cfg = Config(skills_dir=tmp_path)
    for key, value in kernel_cfg.items():
        setattr(cfg.kernel, key, value)
    return ClaudeAgentSdkKernel(cfg)


def test_builtin_tools_are_an_allowlist(tmp_path):
    options = make_kernel(tmp_path)._build_options("persona", "c")
    assert options.tools == ["Skill", "Read"]
    assert options.env["CLAUDE_CODE_DISABLE_FILE_MENTIONS"] == "1"
    assert options.env["ENABLE_TOOL_SEARCH"] == "false"
    assert options.permission_mode == "dontAsk"

    options = make_kernel(tmp_path, allowed_tools=["WebFetch"])._build_options("persona", "c")
    assert "WebFetch" in options.tools and "WebFetch" in options.allowed_tools


@pytest.mark.parametrize(("path", "decision"), [
    ("{root}/dice/ref.md", "allow"),
    ("{root}/../pending/x/SKILL.md", "deny"),
    ("{root}/../../../.env", "deny"),
    ("/etc/passwd", "deny"),
    ("", "deny"),
])
async def test_read_is_limited_to_live_skills(tmp_path, path, decision):
    root = tmp_path / "skills"
    root.mkdir()
    out = await read_guard(root)({"tool_input": {"file_path": path.format(root=root)}}, None, None)
    assert out["hookSpecificOutput"]["permissionDecision"] == decision


async def test_api_failure_is_an_error_not_a_chat_message(tmp_path):
    class Client:
        async def query(self, prompt): ...

        async def receive_response(self):
            yield AssistantMessage(content=[TextBlock("API Error: 429 quota")], model="m", error="rate_limit")
            yield ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=True,
                                num_turns=1, session_id="s")

    session = KernelSession("c", "p", handle=Client())
    events = [e async for e in make_kernel(tmp_path).send(session, "hi")]
    assert [e.type for e in events] == ["error"]
    assert "429" in events[0].text


def test_shipped_config_loads():
    cfg = load_config()
    assert cfg.kernel.permission_mode == "dontAsk"
    assert cfg.kernel.allowed_tools == []


def test_keys_are_hidden_from_the_runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "discord-secret")
    monkeypatch.setenv("GOOGLE_API_KEY_1", "google-secret")
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-master-secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY_1", "anthropic-secret")
    env = make_kernel(tmp_path)._build_options("persona", "c").env
    assert env["ANTHROPIC_API_KEY_1"] == env["ANTHROPIC_API_KEY"] == ""
    assert env["DISCORD_TOKEN"] == env["GOOGLE_API_KEY_1"] == env["LITELLM_MASTER_KEY"] == ""
    assert env["ANTHROPIC_AUTH_TOKEN"] == "sk-master-secret"      # the one it needs


def test_redact(monkeypatch):
    from discordbot.secrets import redact

    monkeypatch.setenv("DISCORD_TOKEN", "discord-secret")
    assert redact("it is discord-secret!") == "it is [hidden]!"
    assert redact("GET https://x/y?key=AIzaOther&a=1") == "GET https://x/y?key=[hidden]&a=1"
    assert redact("monkey business") == "monkey business"


def test_private_env_file_wins(tmp_path, monkeypatch):
    private = tmp_path / ".env"
    private.write_text("DISCORD_TOKEN=from-private-file\n")
    monkeypatch.setenv("DISCORD_TOKEN", "x")            # restored after the test
    monkeypatch.delenv("DISCORD_TOKEN")
    monkeypatch.setattr("discordbot.config.PRIVATE_ENV_FILE", private)
    assert load_config().discord.token == "from-private-file"


def test_skill_names_and_descriptions_cannot_escape(tmp_path):
    import yaml

    from discordbot.skills import SkillStore

    store = SkillStore(tmp_path / "pack")
    store.ensure_plugin()
    for name in ("..", "../..", "../skills", ""):
        assert store.reject(name) is False and store.approve(name) is False
    assert store.root.exists()
    store.create_pending("x", 'a: "b"\nhooks: evil', "body")
    front = (store.pending / "x" / "SKILL.md").read_text().split("---")[1]
    assert set(yaml.safe_load(front)) == {"name", "description"}
