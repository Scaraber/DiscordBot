"""mem0 OSS backend (planned — ARCHITECTURE.md §6).

TODO(v4.x), copy the documented pattern (github.com/mem0ai/mem0):
    from mem0 import Memory
    m = Memory.from_config({...chroma + sqlite under ./data/memory...})
    m.add(turn_text, user_id=...)        # after each turn (TURN_COMPLETED event)
    m.search(query, user_id=..., limit=k)  # before each turn
Also: per-user cap enforcement (prune), alias table (user_id <-> nicknames)
in SQLite, extraction routed through a 'cheap'-tagged model on the proxy.
"""
from __future__ import annotations


class Mem0Memory:
    def __init__(self, cfg) -> None:
        raise NotImplementedError(
            "mem0 backend not implemented yet; set memory_provider: 'null' in config.yaml"
        )
