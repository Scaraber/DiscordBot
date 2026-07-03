"""Kernel adapter: Claude Agent SDK (the Claude Code engine as a library).

Verified against claude-agent-sdk 0.2.x:
  - ClaudeSDKClient(options).connect() / .query(prompt) / .receive_response()
  - ClaudeAgentOptions(system_prompt=, model=, env=, allowed_tools=, ...)
  - env dict points each session at the LiteLLM proxy (ANTHROPIC_BASE_URL).
  - Service tools plug in per-session via a tools_factory -> in-process MCP
    server "bot" (create_sdk_mcp_server), so tools know their conversation.

Requires the Claude Code CLI runtime (bundled in recent wheels, else:
  npm install -g @anthropic-ai/claude-code  or kernel.cli_path in config.yaml)
"""
from __future__ import annotations

import logging
import os
from typing import AsyncIterator, Callable

from .port import KernelEvent, KernelSession

log = logging.getLogger(__name__)

ToolsFactory = Callable[[str], list]


class ClaudeAgentSdkKernel:
    def __init__(self, cfg) -> None:
        self._cfg = cfg.kernel
        self._plugin_dir = str(cfg.skills_dir)   # data/skillpack — native SKILL.md home
        self._tools_factory: ToolsFactory | None = None
        self._clients: dict[str, object] = {}

    # ------------------------------------------------------------------ setup
    def set_tools_factory(self, factory: ToolsFactory) -> None:
        """Services provide a factory(conversation_id) -> [SdkMcpTool, ...].
        Called once at app build; used for every session opened after."""
        self._tools_factory = factory

    def _build_options(self, system_prompt: str, conversation_id: str):
        from claude_agent_sdk import ClaudeAgentOptions, create_sdk_mcp_server

        env: dict[str, str] = {}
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
            allowed_tools=allowed,
            disallowed_tools=list(self._cfg.disallowed_tools),
            mcp_servers=mcp_servers,
            cli_path=self._cfg.cli_path or None,
            setting_sources=[],          # ignore host machine's ~/.claude settings
            plugins=[{"type": "local", "path": self._plugin_dir}],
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
        try:
            await client.query(prompt)
            async for message in client.receive_response():
                if isinstance(message, AssistantMessage):
                    for block in message.content:
                        if isinstance(block, TextBlock):
                            yield KernelEvent("text", text=block.text)
                        elif isinstance(block, ToolUseBlock):
                            yield KernelEvent("tool_use", data={"name": block.name})
                        elif isinstance(block, ThinkingBlock):
                            yield KernelEvent("thinking")
                elif isinstance(message, ResultMessage):
                    yield KernelEvent(
                        "done",
                        data={
                            "cost_usd": getattr(message, "total_cost_usd", None),
                            "usage": getattr(message, "usage", None),
                            "num_turns": getattr(message, "num_turns", None),
                            "is_error": getattr(message, "is_error", False),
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
