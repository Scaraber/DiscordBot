"""Session manager — kept out of the orchestrator.

Owns: conversation <-> kernel-session mapping, per-conversation turn
serialization, per-user rate limits, active persona override. Knows nothing about prompting or Discord.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field

from .kernel.port import KernelPort, KernelSession

log = logging.getLogger(__name__)


@dataclass
class ConversationHandle:
    conversation_id: str
    kernel_session: KernelSession | None = None
    persona_name: str | None = None            # per-conversation persona override
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_used: float = 0.0


class RateLimiter:
    """Sliding-window per-user limiter."""

    def __init__(self, max_events: int, per_seconds: int) -> None:
        self.max_events = max_events
        self.per_seconds = per_seconds
        self._events: dict[str, list[float]] = {}

    def allow(self, user_id: str) -> bool:
        now = time.monotonic()
        window = [t for t in self._events.get(user_id, []) if now - t < self.per_seconds]
        if len(window) >= self.max_events:
            self._events[user_id] = window
            return False
        window.append(now)
        self._events[user_id] = window
        return True


class SessionManager:
    def __init__(self, kernel: KernelPort, cfg) -> None:
        self._kernel = kernel
        self._cfg = cfg
        self._handles: dict[str, ConversationHandle] = {}
        self.rate_limiter = RateLimiter(cfg.rate_limit.user_messages, cfg.rate_limit.per_seconds)

    def handle_for(self, conversation_id: str) -> ConversationHandle:
        if conversation_id not in self._handles:
            self._handles[conversation_id] = ConversationHandle(conversation_id)
        return self._handles[conversation_id]

    async def kernel_session(self, handle: ConversationHandle, system_prompt: str) -> KernelSession:
        """Open lazily; reopen if the persona (system prompt) changed — hot-swap."""
        ks = handle.kernel_session
        if ks is not None and ks.system_prompt != system_prompt:
            await self._kernel.close(ks)
            ks = None
        if ks is None:
            ks = await self._kernel.open_session(handle.conversation_id, system_prompt)
            handle.kernel_session = ks
        handle.last_used = time.monotonic()
        return ks

    def set_persona(self, conversation_id: str, persona_name: str) -> None:
        self.handle_for(conversation_id).persona_name = persona_name

    async def close_all(self) -> int:
        """Close all kernel sessions (personas kept). Next message reopens them —
        used after /skills approve so new skills are discovered."""
        closed = 0
        for handle in self._handles.values():
            if handle.kernel_session is not None:
                await self._kernel.close(handle.kernel_session)
                handle.kernel_session = None
                closed += 1
        return closed

    async def close_when_idle(self, idle_minutes: float = 0) -> int:
        """Close sessions that had no message for this long, waiting for running turns.
        A closed conversation starts fresh: long ones resend everything with each message."""
        closed = 0
        for handle in list(self._handles.values()):
            if idle_minutes and handle.lock.locked():
                continue                              # in use, so not idle
            async with handle.lock:
                if handle.kernel_session and time.monotonic() - handle.last_used >= idle_minutes * 60:
                    await self._kernel.close(handle.kernel_session)
                    handle.kernel_session = None
                    closed += 1
        return closed

    @property
    def busy(self) -> bool:
        return any(h.lock.locked() for h in self._handles.values())

    @property
    def active_count(self) -> int:
        return len(self._handles)

    async def shutdown(self) -> None:
        for handle in self._handles.values():
            if handle.kernel_session:
                await self._kernel.close(handle.kernel_session)
        await self._kernel.shutdown()
