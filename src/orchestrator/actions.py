"""Typed actions: agent output -> channel rendering (ARCHITECTURE.md §5).

Adapters render what they support; the composer degrades what they don't
(e.g. a poll becomes numbered text on a channel without polls).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Action:
    pass


@dataclass
class SayAction(Action):
    text: str


@dataclass
class EmbedAction(Action):
    title: str = ""
    description: str = ""
    url: str = ""
    image_url: str = ""


@dataclass
class PollAction(Action):
    question: str
    answers: list[str] = field(default_factory=list)   # Discord: 1..10
    duration_hours: int = 24
    multi: bool = False


@dataclass
class ImageAction(Action):
    prompt: str


@dataclass
class ReactAction(Action):
    emoji: str


@dataclass
class ThreadAction(Action):
    name: str
