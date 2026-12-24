"""Kernel adapter: opencode server (planned alternative — ARCHITECTURE.md §0).

TODO(v4.x): implement against `opencode serve` HTTP API:
  - open_session  -> POST /session
  - send          -> POST /session/{id}/message, stream SSE events
  - cancel/close  -> corresponding endpoints
opencode is fully OSS and multi-provider native; costs a Bun/TS runtime on the
host. Existing solution to copy first: the official opencode JS SDK's HTTP
calls (github.com/anomalyco/opencode) — mirror its endpoints, don't invent.
"""
from __future__ import annotations

from collections.abc import AsyncIterator

from .port import KernelEvent, KernelSession


class OpencodeKernel:
    def __init__(self, cfg) -> None:
        raise NotImplementedError(
            "opencode adapter is planned but not implemented; "
            "set kernel.adapter to 'claude_agent_sdk' or 'mock' in config/config.yaml"
        )

    async def open_session(self, conversation_id: str, system_prompt: str) -> KernelSession: ...
    async def send(self, session: KernelSession, prompt: str) -> AsyncIterator[KernelEvent]: ...
    async def cancel(self, session: KernelSession) -> None: ...
    async def close(self, session: KernelSession) -> None: ...
    async def shutdown(self) -> None: ...
