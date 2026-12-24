"""HistoryRegistry: lets kernel tools fetch older channel messages on demand.

Adapters register a fetcher per conversation (Discord: channel.history;
CLI: its rolling buffer). The channel_history tool looks the fetcher up by
conversation_id — the gateway stays the only layer that touches platform APIs.
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from .envelope import ContextMessage

log = logging.getLogger(__name__)

# fetcher(limit) -> messages oldest -> newest
HistoryFetcher = Callable[[int], Awaitable[list[ContextMessage]]]

MAX_FETCH = 100


class HistoryRegistry:
    def __init__(self) -> None:
        self._fetchers: dict[str, HistoryFetcher] = {}

    def register(self, conversation_id: str, fetcher: HistoryFetcher) -> None:
        self._fetchers[conversation_id] = fetcher

    async def fetch(self, conversation_id: str, limit: int = 30) -> list[ContextMessage] | None:
        """None = no fetcher for this conversation; [] = nothing found."""
        fetcher = self._fetchers.get(conversation_id)
        if fetcher is None:
            return None
        try:
            return await fetcher(max(1, min(int(limit), MAX_FETCH)))
        except Exception:  # noqa: BLE001
            log.exception("history fetch failed for %s", conversation_id)
            return []
