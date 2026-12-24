"""KernelPort — the swappable boundary around the adopted agent harness.

Rule (ARCHITECTURE.md §0): nothing outside src/kernel/ may import
claude_agent_sdk (or an opencode client). Swapping the kernel must cost one
adapter file, nothing else.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass
class KernelEvent:
    type: str                 # "text" | "thinking" | "tool_use" | "done" | "error"
    text: str = ""
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class KernelSession:
    conversation_id: str
    system_prompt: str
    handle: Any = None        # adapter-private (e.g. ClaudeSDKClient)


@runtime_checkable
class KernelPort(Protocol):
    async def open_session(self, conversation_id: str, system_prompt: str) -> KernelSession:
        """Create (or resume) a session bound to one conversation."""
        ...

    async def send(self, session: KernelSession, prompt: str) -> AsyncIterator[KernelEvent]:
        """Run one agentic turn; stream events; always end with done or error."""
        ...

    async def cancel(self, session: KernelSession) -> None: ...

    async def close(self, session: KernelSession) -> None: ...

    async def shutdown(self) -> None: ...
