"""Channel-agnostic message envelope.

Every adapter converts its platform's message into this shape. Nothing outside
channels/discord imports discord.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# What a reply can contain on Discord. The admin app shows the prompt with these.
DISCORD_CAN = ("text", "poll", "image", "reaction", "mention", "thread")


@dataclass
class Attachment:
    kind: str          # "image" | "file" | ...
    url: str
    filename: str = ""


@dataclass
class ContextMessage:
    author_display: str
    author_id: str
    content: str
    is_bot: bool = False
    age_minutes: float = -1.0          # -1 = unknown (e.g. CLI)

    def _age_label(self) -> str:
        m = self.age_minutes
        if m < 0:
            return ""
        if m < 1:
            return "[just now] "
        if m < 60:
            return f"[{int(m)}m ago] "
        if m < 60 * 24:
            return f"[{int(m // 60)}h ago] "
        return f"[{int(m // (60 * 24))}d ago] "

    def format(self) -> str:
        tag = " [bot]" if self.is_bot else ""
        return f"{self._age_label()}{self.author_display}{tag} (<@{self.author_id}>): {self.content}"


@dataclass
class MessageEnvelope:
    channel: str                      # adapter id, e.g. "discord"
    conversation_id: str              # e.g. "discord:guild123:chan456" / "discord:dm:user9"
    user_id: str
    user_display: str
    content: str
    attachments: list[Attachment] = field(default_factory=list)
    reply_chain: list[ContextMessage] = field(default_factory=list)     # oldest → newest
    recent_messages: list[ContextMessage] = field(default_factory=list) # oldest → newest
    capabilities: tuple[str, ...] = ("text",)
    conversation_name: str = ""       # for people, e.g. "#general, My Server"
