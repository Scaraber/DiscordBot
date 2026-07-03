"""MemoryProvider interface (§6) — mem0 is the planned default backend,
NullMemory keeps the bot functional without it. Swappable by config.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class MemoryProvider(Protocol):
    async def notes_for(self, user_ids: list[str], query: str, k: int = 5) -> list[str]:
        """Top-k memory notes about these users, relevant to the query (RAG)."""
        ...

    async def remember(self, user_id: str, text: str) -> None: ...

    async def set_alias(self, user_id: str, alias: str) -> None: ...

    async def prune(self, user_id: str) -> None: ...


class NullMemory:
    """No-op memory — default until the mem0 backend lands."""

    async def notes_for(self, user_ids: list[str], query: str, k: int = 5) -> list[str]:
        return []

    async def remember(self, user_id: str, text: str) -> None:
        return None

    async def set_alias(self, user_id: str, alias: str) -> None:
        return None

    async def prune(self, user_id: str) -> None:
        return None


def build_memory(cfg) -> MemoryProvider:
    if cfg.memory_provider == "mem0":
        from .mem0_backend import Mem0Memory
        return Mem0Memory(cfg)
    return NullMemory()
