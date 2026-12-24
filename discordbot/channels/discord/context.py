"""Discord context collection: reply chain + last-N history -> envelope.

Backlog rules (stale-context bugfix):
  - channel backlog is capped by count AND age (discord.context_max_age_minutes)
  - every context message carries its age so the model can judge relevance
  - reply chains are exempt from the age cutoff: replying to an old message
    is a deliberate act, so that context is wanted.
"""
from __future__ import annotations

import logging

import discord

from ..envelope import DISCORD_CAN, Attachment, ContextMessage, MessageEnvelope

log = logging.getLogger(__name__)

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp")


def conversation_id(message: discord.Message) -> str:
    if message.guild is None:
        return f"discord:dm:{message.author.id}"
    return f"discord:{message.guild.id}:{message.channel.id}"


def _age_minutes(message: discord.Message) -> float:
    try:
        return max(0.0, (discord.utils.utcnow() - message.created_at).total_seconds() / 60.0)
    except Exception:  # noqa: BLE001
        return -1.0


def _to_context(message: discord.Message) -> ContextMessage:
    return ContextMessage(
        author_display=message.author.display_name,
        author_id=str(message.author.id),
        content=message.clean_content or message.content,
        is_bot=message.author.bot,
        age_minutes=_age_minutes(message),
    )


async def walk_reply_chain(message: discord.Message, max_depth: int) -> list[ContextMessage]:
    """Follow message.reference upward; returns oldest -> newest, excluding
    the trigger message itself. No age cutoff — replies are deliberate."""
    chain: list[ContextMessage] = []
    current = message
    for _ in range(max_depth):
        ref = current.reference
        if ref is None or ref.message_id is None:
            break
        try:
            resolved = ref.resolved if isinstance(ref.resolved, discord.Message) else None
            current = resolved or await message.channel.fetch_message(ref.message_id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            log.debug("reply chain walk stopped: unfetchable reference")
            break
        chain.insert(0, _to_context(current))
    return chain


def extract_attachments(message: discord.Message) -> list[Attachment]:
    out: list[Attachment] = []
    for att in message.attachments:
        kind = "image" if att.filename.lower().endswith(IMAGE_SUFFIXES) else "file"
        out.append(Attachment(kind=kind, url=att.url, filename=att.filename))
    return out


async def build_envelope(message: discord.Message, cfg) -> MessageEnvelope:
    chain = await walk_reply_chain(message, cfg.discord.reply_chain_depth)
    recent = await _recent(message, cfg, chain)
    return MessageEnvelope(
        channel="discord",
        conversation_id=conversation_id(message),
        user_id=str(message.author.id),
        user_display=message.author.display_name,
        content=message.clean_content or message.content,
        attachments=extract_attachments(message),
        reply_chain=chain,
        recent_messages=recent,
        conversation_name=(f"Direct message, {message.author.display_name}" if message.guild is None
                           else f"#{getattr(message.channel, 'name', 'channel')}, {getattr(message.guild, 'name', 'server')}"),
        capabilities=DISCORD_CAN,
    )


async def _recent(message: discord.Message, cfg, chain: list[ContextMessage]) -> list[ContextMessage]:
    """Last N channel messages before the trigger, oldest -> newest.
    Skips: reply-chain duplicates, other bots (configurable), and anything
    older than context_max_age_minutes (history is newest-first, so the first
    too-old message ends the scan)."""
    limit = cfg.discord.context_depth
    if limit <= 0:
        return []
    max_age = cfg.discord.context_max_age_minutes
    include_bots = cfg.discord.include_bot_messages
    chain_texts = {(m.author_id, m.content) for m in chain}
    collected: list[ContextMessage] = []
    try:
        async for msg in message.channel.history(limit=limit * 3, before=message):
            ctx = _to_context(msg)
            if max_age > 0 and ctx.age_minutes > max_age:
                break                       # everything further back is even older
            if (ctx.author_id, ctx.content) in chain_texts:
                continue
            is_me = msg.author.id == (msg.guild.me.id if msg.guild else 0)
            if ctx.is_bot and not include_bots and not is_me:
                continue
            collected.append(ctx)
            if len(collected) >= limit:
                break
    except (discord.Forbidden, discord.HTTPException):
        log.debug("history fetch failed; continuing without recent context")
    return list(reversed(collected))


def make_history_fetcher(channel):
    """Fetcher for HistoryRegistry: last N channel messages, oldest -> newest,
    NO age cutoff — the agent asked for history deliberately."""
    async def fetch(limit: int):
        collected = []
        async for msg in channel.history(limit=limit):
            collected.append(_to_context(msg))
        return list(reversed(collected))
    return fetch
