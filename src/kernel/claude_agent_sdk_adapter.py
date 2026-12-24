"""Kernel adapter: Claude Agent SDK (the Claude Code engine as a library).

Verified against claude-agent-sdk 0.2.205:
  - ClaudeSDKClient(options).connect() / .query(prompt) / .receive_response()
  - ClaudeAgentOptions(system_prompt=, model=, env=, allowed_tools=, ...)
  - env dict points each session at the LiteLLM proxy (ANTHROPIC_BASE_URL).
  - Service tools plug in per-session via a tools_factory -> in-process MCP
    server "bot" (create_sdk_mcp_server), so tools know their conversation.

Chat messages are untrusted input, so the kernel gets as little of the host as
possible: built-in tools are an allowlist (new ones added by a runtime update
stay off), Read only works inside the live skills folder, and "@path" in a chat
message is never expanded into file contents.

The Claude Code runtime is bundled in the SDK wheel on common platforms; set
kernel.cli_path in config.yaml to use another one.
"""
from __future__ import annotations

import json
import logging
import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path

from ..secrets import secret_env_names
from .port import KernelEvent, KernelSession

log = logging.getLogger(__name__)

ToolsFactory = Callable[[str], list]

# Built-ins needed for SKILL.md support; everything else comes from our own tools.
SKILL_TOOLS = ("Skill", "Read")

# The only keys the runtime may see (used when it talks to Anthropic directly).
RUNTIME_KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")

RUNTIME_ENV = {
    # Our tools must be in the prompt: deferred loading ("tool search") relies on
    # an Anthropic-only API feature that other providers behind LiteLLM lack.
    "ENABLE_TOOL_SEARCH": "false",
    "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "1",
    "CLAUDE_CODE_DISABLE_FILE_MENTIONS": "1",       # "@/path" in chat must not read files
    "CLAUDE_CODE_DISABLE_BUNDLED_SKILLS": "1",      # coding skills; only ours are wanted
    "CLAUDE_CODE_DISABLE_TERMINAL_TITLE": "1",      # saves one model call per session
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_MAX_RETRIES": "0",                 # the proxy already tried every key; answer now
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
}


def read_guard(allowed_dir: Path):
    """PreToolUse hook: Read may only open files inside allowed_dir."""
    root = allowed_dir.resolve()

    async def guard(hook_input: dict, tool_use_id: str | None, context) -> dict:
        raw = str((hook_input.get("tool_input") or {}).get("file_path", ""))
        ok = bool(raw) and (root / raw).resolve().is_relative_to(root)
        if not ok:
            log.warning("blocked Read outside the skills folder: %r", raw[:200])
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow" if ok else "deny",
                "permissionDecisionReason": "Only files of installed skills can be read.",
            }
        }

    return guard


class ClaudeAgentSdkKernel:
    def __init__(self, cfg) -> None:
        self._cfg = cfg.kernel
        self._plugin_dir = Path(cfg.skills_dir)  # data/skillpack — native SKILL.md home
        self._tools_factory: ToolsFactory | None = None
        self._clients: dict[str, object] = {}

    # ------------------------------------------------------------------ setup
    def set_tools_factory(self, factory: ToolsFactory) -> None:
        """Services provide a factory(conversation_id) -> [SdkMcpTool, ...].
        Called once at app build; used for every session opened after."""
        self._tools_factory = factory

    def _build_options(self, system_prompt: str, conversation_id: str):
        from claude_agent_sdk import ClaudeAgentOptions, HookMatcher, create_sdk_mcp_server

        # The subprocess inherits our environment: blank the keys it has no use for.
        env = {name: "" for name in secret_env_names() if name not in RUNTIME_KEYS}
        env.update(RUNTIME_ENV)
        if self._cfg.base_url:
            env["ANTHROPIC_BASE_URL"] = self._cfg.base_url
            token = os.getenv(self._cfg.auth_token_env, "")
            if token:
                env["ANTHROPIC_AUTH_TOKEN"] = token
                env["ANTHROPIC_API_KEY"] = ""   # force bearer auth toward the proxy

        allowed = list(self._cfg.allowed_tools)
        mcp_servers = {}
        if self._tools_factory is not None:
            tools = self._tools_factory(conversation_id)
            if tools:
                mcp_servers["bot"] = create_sdk_mcp_server("bot", tools=tools)
                allowed.append("mcp__bot")      # allow the whole in-process server

        return ClaudeAgentOptions(
            system_prompt=system_prompt,
            model=self._cfg.model or None,
            env=env,
            max_turns=self._cfg.max_turns,
            permission_mode=self._cfg.permission_mode,
            tools=[*SKILL_TOOLS, *self._cfg.allowed_tools],
            allowed_tools=allowed,
            disallowed_tools=list(self._cfg.disallowed_tools),
            mcp_servers=mcp_servers,
            strict_mcp_config=True,      # only our in-process server
            hooks={"PreToolUse": [HookMatcher(
                matcher="Read", hooks=[read_guard(self._plugin_dir / "skills")])]},
            cli_path=self._cfg.cli_path or None,
            settings=json.dumps({"disableSkillShellExecution": True}),   # no !`cmd` in SKILL.md
            setting_sources=[],          # ignore host machine's ~/.claude settings
            plugins=[{"type": "local", "path": str(self._plugin_dir)}],
            skills="all",                # kernel discovers data/skillpack/skills/*/SKILL.md
        )

    # ------------------------------------------------------------- KernelPort
    async def open_session(self, conversation_id: str, system_prompt: str) -> KernelSession:
        from claude_agent_sdk import ClaudeSDKClient

        client = ClaudeSDKClient(options=self._build_options(system_prompt, conversation_id))
        await client.connect()
        self._clients[conversation_id] = client
        log.info("kernel session opened: %s", conversation_id)
        return KernelSession(conversation_id, system_prompt, handle=client)

    async def send(self, session: KernelSession, prompt: str) -> AsyncIterator[KernelEvent]:
        from claude_agent_sdk import (
            AssistantMessage,
            ResultMessage,
            TextBlock,
            ThinkingBlock,
            ToolUseBlock,
        )

        client = session.handle
        api_error = ""
        try:
            await client.query(prompt)
            async for message in client.receive_response():
                if isinstance(message, AssistantMessage):
                    if message.error:    # API failure rendered as text — report, don't chat it
                        api_error = " ".join(
                            [message.error, *(b.text for b in message.content if isinstance(b, TextBlock))]
                        )
                        continue
                    for block in message.content:
                        if isinstance(block, TextBlock):
                            yield KernelEvent("text", text=block.text)
                        elif isinstance(block, ToolUseBlock):
                            yield KernelEvent("tool_use", data={"name": block.name})
                        elif isinstance(block, ThinkingBlock):
                            yield KernelEvent("thinking")
                elif isinstance(message, ResultMessage):
                    if message.is_error and api_error:
                        yield KernelEvent("error", text=api_error)
                        return
                    yield KernelEvent(
                        "done",
                        data={
                            "usage": message.usage,
                            "num_turns": message.num_turns,
                            "is_error": message.is_error,
                        },
                    )
                    return
            yield KernelEvent("done")
        except Exception as exc:  # noqa: BLE001 — surface as event, session survives
            log.exception("kernel turn failed for %s", session.conversation_id)
            yield KernelEvent("error", text=str(exc))

    async def cancel(self, session: KernelSession) -> None:
        try:
            await session.handle.interrupt()
        except Exception:  # noqa: BLE001
            log.warning("interrupt failed for %s", session.conversation_id)

    async def close(self, session: KernelSession) -> None:
        client = self._clients.pop(session.conversation_id, None)
        if client is not None:
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001
                log.warning("disconnect failed for %s", session.conversation_id)

    async def shutdown(self) -> None:
        for conversation_id in list(self._clients):
            await self.close(KernelSession(conversation_id, "", handle=None))
