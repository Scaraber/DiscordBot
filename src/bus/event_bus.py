"""In-process asyncio pub/sub (ARCHITECTURE.md §3).

Deliberately tiny. If the bot ever spans processes, swap this class for a
Redis-backed implementation — subscribers keep the same signature.
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

log = logging.getLogger(__name__)

Handler = Callable[[Any], Awaitable[None]]


class Topics:
    MESSAGE_RECEIVED = "message.received"
    REACTION_ADDED = "reaction.added"
    POLL_CLOSED = "poll.closed"
    IMAGE_REQUESTED = "image.requested"
    IMAGE_FINISHED = "image.finished"
    MEMORY_UPDATED = "memory.updated"
    MODEL_COOLDOWN = "model.cooldown"
    SKILL_CREATED = "skill.created"
    TURN_COMPLETED = "turn.completed"     # fired post-reply; memory extraction hangs here


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = defaultdict(list)
        self._tasks: set[asyncio.Task] = set()

    def subscribe(self, topic: str, handler: Handler) -> None:
        self._handlers[topic].append(handler)

    def publish(self, topic: str, payload: Any = None) -> None:
        """Fire-and-forget: handlers run as tasks, never block the publisher."""
        for handler in self._handlers.get(topic, []):
            task = asyncio.create_task(self._run(handler, topic, payload))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _run(self, handler: Handler, topic: str, payload: Any) -> None:
        try:
            await handler(payload)
        except Exception:  # noqa: BLE001 — bus must never die from one handler
            log.exception("handler failed for topic %s", topic)

    async def drain(self) -> None:
        """Await all in-flight handlers (used by tests and shutdown)."""
        if self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
