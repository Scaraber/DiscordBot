"""Deterministic kernel for tests and offline development (no CLI, no network)."""
from __future__ import annotations

from collections.abc import AsyncIterator

from .port import KernelEvent, KernelSession


class MockKernel:
    def __init__(self, reply_template: str = "[mock] {prompt}") -> None:
        self.reply_template = reply_template
        self.sent: list[tuple[str, str]] = []      # (conversation_id, prompt)
        self.tools_factory = None
        self.opened: list[str] = []
        self.closed: list[str] = []

    def set_tools_factory(self, factory) -> None:   # parity with real adapter
        self.tools_factory = factory

    async def open_session(self, conversation_id: str, system_prompt: str) -> KernelSession:
        self.opened.append(conversation_id)
        return KernelSession(conversation_id, system_prompt)

    async def send(self, session: KernelSession, prompt: str) -> AsyncIterator[KernelEvent]:
        self.sent.append((session.conversation_id, prompt))
        yield KernelEvent("text", text=self.reply_template.format(prompt=prompt))
        yield KernelEvent("done", data={"cost_usd": 0.0, "num_turns": 1, "is_error": False})

    async def cancel(self, session: KernelSession) -> None:
        pass

    async def close(self, session: KernelSession) -> None:
        self.closed.append(session.conversation_id)

    async def shutdown(self) -> None:
        pass
