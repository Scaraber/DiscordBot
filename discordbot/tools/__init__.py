"""Tools the agent can call itself. Built per conversation, so each tool knows
which conversation it acts on."""
from __future__ import annotations


def text_result(message: str) -> dict:
    return {"content": [{"type": "text", "text": message}]}


def build_tools(conversation_id: str, *, personas, sessions, history, skills, sandbox=None) -> list:
    from .code import build_code_tools
    from .history import build_history_tools
    from .personas import build_persona_tools
    from .skills import build_skill_tools
    from .web import build_web_tools

    return [
        *build_persona_tools(personas, sessions, conversation_id),
        *build_history_tools(history, conversation_id),
        *build_web_tools(),
        *build_code_tools(sandbox),
        *build_skill_tools(skills),
    ]
