"""History tool: fetch older channel history
when the current message references something outside the default context.
"""
from __future__ import annotations

import logging

from ..channels.history import MAX_FETCH, HistoryRegistry
from . import text_result

log = logging.getLogger(__name__)


def build_history_tools(registry: HistoryRegistry, conversation_id: str) -> list:
    from claude_agent_sdk import tool

    @tool(
        "channel_history",
        "Fetch the last N messages from this channel, INCLUDING old ones beyond your "
        "default context window. Use when the current message references something you "
        "can't see — an earlier conversation, 'what did X say', 'that thing from "
        "yesterday', an inside joke. Treat results as background information, not "
        "something to respond to directly.",
        {"limit": int},
    )
    async def channel_history(args: dict) -> dict:
        limit = int(args.get("limit", 30) or 30)
        messages = await registry.fetch(conversation_id, limit)
        if messages is None:
            return text_result("History isn't available for this conversation.")
        if not messages:
            return text_result("No further history found.")
        log.info("agent fetched %d history messages in %s", len(messages), conversation_id)
        return text_result(
            f"Channel history, oldest first, with message age (max {MAX_FETCH} per call). "
            "Background only — respond to the current message, informed by this:\n"
            + "\n".join(m.format() for m in messages)
        )

    return [channel_history]
