"""Session manager (ARCHITECTURE.md §4) — kept out of the orchestrator.

Owns: conversation <-> kernel-session mapping, per-conversation turn
serialization, per-user rate limits, active persona override, cancellation,
idle eviction. Knows nothing about prompting or Discord.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field

from ..kernel.port import KernelPort, KernelSession

log = logging.getLogger(__name__)


@dataclass
class ConversationHandle:
    conversation_id: str
    kernel_session: KernelSession | None = None
    persona_name: str | None = None            # per-conversation persona override
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    current_task: asyncio.Task | None = None
    last_active: float = field(default_factory=time.monotonic)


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
        handle = self._handles[conversation_id]
        handle.last_active = time.monotonic()
        return handle

    async def kernel_session(self, handle: ConversationHandle, system_prompt: str) -> KernelSession:
        """Open lazily; reopen if the persona (system prompt) changed — hot-swap."""
        ks = handle.kernel_session
        if ks is not None and ks.system_prompt != system_prompt:
            await self._kernel.close(ks)
            ks = None
        if ks is None:
            ks = await self._kernel.open_session(handle.conversation_id, system_prompt)
            handle.kernel_session = ks
        return ks

    def set_persona(self, conversation_id: str, persona_name: str) -> None:
        self.handle_for(conversation_id).persona_name = persona_name

    async def cancel(self, conversation_id: str) -> bool:
        handle = self._handles.get(conversation_id)
        if handle and handle.current_task and not handle.current_task.done():
            if handle.kernel_session:
                await self._kernel.cancel(handle.kernel_session)
            handle.current_task.cancel()
            return True
        return False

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

    async def evict_idle(self) -> int:
        """Close kernel sessions idle past the configured window; returns count."""
        cutoff = time.monotonic() - self._cfg.kernel.idle_session_minutes * 60
        evicted = 0
        for conversation_id, handle in list(self._handles.items()):
            if handle.last_active < cutoff and (
                handle.current_task is None or handle.current_task.done()
            ):
                if handle.kernel_session:
                    await self._kernel.close(handle.kernel_session)
                del self._handles[conversation_id]
                evicted += 1
        if evicted:
            log.info("evicted %d idle sessions", evicted)
        return evicted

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
