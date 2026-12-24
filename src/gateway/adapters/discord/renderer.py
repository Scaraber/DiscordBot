"""Render typed actions to Discord (full-length passthrough out).

Constraints honored (Discord API v10):
  - 2000-char message limit -> smart chunking, first chunk sent as a reply
  - a poll and an attachment can never share one message -> always separate sends
  - polls: 2..10 answers
"""
from __future__ import annotations

import datetime
import logging

import discord

from ....orchestrator.actions import (
    Action,
    EmbedAction,
    ImageAction,
    PollAction,
    ReactAction,
    SayAction,
    ThreadAction,
)

log = logging.getLogger(__name__)

MAX_LEN = 2000
ALLOWED_MENTIONS = discord.AllowedMentions(users=True, everyone=False, roles=False)


def chunk_text(text: str, limit: int = MAX_LEN) -> list[str]:
    """Split on paragraph > line > hard boundaries, keeping chunks <= limit."""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        window = remaining[:limit]
        cut = max(window.rfind("\n\n"), window.rfind("\n"), window.rfind(". "))
        if cut < limit // 4:      # no decent boundary — hard cut
            cut = limit
        chunks.append(remaining[:cut].rstrip())
        remaining = remaining[cut:].lstrip()
    if remaining:
        chunks.append(remaining)
    return chunks


async def render(actions: list[Action], trigger: discord.Message) -> None:
    channel = trigger.channel
    first_send = True
    for action in actions:
        try:
            if isinstance(action, SayAction):
                for chunk in chunk_text(action.text):
                    if first_send:
                        await trigger.reply(chunk, allowed_mentions=ALLOWED_MENTIONS)
                        first_send = False
                    else:
                        await channel.send(chunk, allowed_mentions=ALLOWED_MENTIONS)
            elif isinstance(action, PollAction):
                poll = discord.Poll(
                    question=action.question[:300],
                    duration=datetime.timedelta(hours=max(1, min(action.duration_hours, 768))),
                    multiple=action.multi,
                )
                for answer in action.answers[:10]:
                    poll.add_answer(text=answer[:55])
                await channel.send(poll=poll)   # never combined with attachments
                first_send = False
            elif isinstance(action, EmbedAction):
                embed = discord.Embed(
                    title=action.title[:256] or None,
                    description=action.description[:4096] or None,
                    url=action.url or None,
                )
                if action.image_url:
                    embed.set_image(url=action.image_url)
                await channel.send(embed=embed)
                first_send = False
            elif isinstance(action, ReactAction) and action.emoji:
                await trigger.add_reaction(action.emoji)
            elif isinstance(action, ThreadAction):
                await trigger.create_thread(name=action.name or "discussion")
            elif isinstance(action, ImageAction):
                # imagegen service not wired yet (services/imagegen TODO)
                await channel.send(f"(image generation coming soon — asked for: {action.prompt[:150]})")
                first_send = False
        except discord.HTTPException:
            log.exception("failed to render %s", type(action).__name__)
