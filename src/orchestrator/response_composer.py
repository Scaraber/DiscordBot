"""Response composer: kernel text -> typed actions (§5).

Parses the [[directive: ...]] markup defined in context_builder.ACTION_GUIDE.
Unsupported directives degrade gracefully (poll -> numbered text).
"""
from __future__ import annotations

import re

from .actions import (
    Action,
    ImageAction,
    PollAction,
    ReactAction,
    SayAction,
    ThreadAction,
)

_DIRECTIVE = re.compile(r"^\s*\[\[(poll-multi|poll|image|react|thread)\s*:\s*(.+?)\]\]\s*$", re.M)
_BLANK_LINES = re.compile(r"\n[ \t]*\n+")   # 2+ newlines (blank lines) -> single break


def _tidy(text: str) -> str:
    """Trim trailing spaces per line and collapse blank lines — chat wants
    single-spaced output, not a blank line between every sentence."""
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n", text).strip()


def compose(text: str, capabilities: tuple[str, ...]) -> list[Action]:
    actions: list[Action] = []
    remainder = text

    for match in _DIRECTIVE.finditer(text):
        kind, body = match.group(1), match.group(2).strip()
        action = _parse_directive(kind, body)
        if action is None:                        # malformed - strip, never leak markup
            remainder = remainder.replace(match.group(0), "")
            continue
        if _supported(action, capabilities):
            actions.append(action)
            remainder = remainder.replace(match.group(0), "")
        else:
            remainder = remainder.replace(match.group(0), _degrade(action))

    say_text = _tidy(remainder)
    if say_text:
        actions.insert(0, SayAction(say_text))
    return actions


def _parse_directive(kind: str, body: str) -> Action | None:
    if kind in ("poll", "poll-multi"):
        parts = [p.strip() for p in body.split("|") if p.strip()]
        if len(parts) < 3:          # question + at least 2 answers
            return None
        return PollAction(question=parts[0], answers=parts[1:11], multi=(kind == "poll-multi"))
    if kind == "image":
        return ImageAction(prompt=body)
    if kind == "react":
        return ReactAction(emoji=body.split()[0] if body else "")
    if kind == "thread":
        return ThreadAction(name=body[:100])
    return None


def _supported(action: Action, capabilities: tuple[str, ...]) -> bool:
    required = {
        PollAction: "poll",
        ImageAction: "image",
        ReactAction: "reaction",
        ThreadAction: "thread",
    }.get(type(action), "text")
    return required in capabilities


def _degrade(action: Action) -> str:
    if isinstance(action, PollAction):
        answers = "\n".join(f"{i + 1}. {a}" for i, a in enumerate(action.answers))
        return f"{action.question}\n{answers}"
    if isinstance(action, ImageAction):
        return f"(image requested: {action.prompt})"
    return ""
