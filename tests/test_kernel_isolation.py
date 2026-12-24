"""The kernel must expose our tools and skills, and nothing else of the host."""
import pytest
from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock

from src.config import Config, load_config
from src.kernel.claude_agent_sdk_adapter import ClaudeAgentSdkKernel, read_guard
from src.kernel.port import KernelSession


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
