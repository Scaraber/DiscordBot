"""Context tools the agent can call itself: fetch older channel history
when the current message references something outside the default context.
"""
from __future__ import annotations

import logging

from ..gateway.history import MAX_FETCH, HistoryRegistry

log = logging.getLogger(__name__)


def _text(message: str) -> dict:
    return {"content": [{"type": "text", "text": message}]}


def build_context_tools(registry: HistoryRegistry, conversation_id: str) -> list:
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
            return _text("History isn't available for this conversation.")
        if not messages:
            return _text("No further history found.")
        log.info("agent fetched %d history messages in %s", len(messages), conversation_id)
        return _text(
            f"Channel history, oldest first, with message age (max {MAX_FETCH} per call). "
            "Background only — respond to the current message, informed by this:\n"
            + "\n".join(m.format() for m in messages)
        )

    return [channel_history]
