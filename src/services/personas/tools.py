"""Persona tools the agent can call itself (ARCHITECTURE.md §6):
list / show / create / switch — the self-editing personality feature.

Tools are built per session so persona_switch knows its conversation.
Note: switching (or editing the active persona) rebuilds the kernel session on
the next message — persona changes apply from the next reply onward.
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)


def _text(message: str) -> dict:
    return {"content": [{"type": "text", "text": message}]}


def build_persona_tools(personas, sessions, conversation_id: str) -> list:
    from claude_agent_sdk import tool

    @tool(
        "persona_list",
        "List all available personalities (name + description). Use before switching.",
        {},
    )
    async def persona_list(args: dict) -> dict:
        entries = [personas.get(n) for n in personas.list_names()]
        if not entries:
            return _text("No personas installed yet — you can create one with persona_create.")
        return _text("\n".join(f"- {p.name}: {p.description or '(no description)'}" for p in entries))

    @tool(
        "persona_show",
        "Show the full prompt of one personality by name.",
        {"name": str},
    )
    async def persona_show(args: dict) -> dict:
        name = args["name"].strip()
        if name not in personas.list_names():
            return _text(f"No persona named '{name}'. Use persona_list to see what exists.")
        p = personas.get(name)
        return _text(f"name: {p.name}\ndescription: {p.description}\n---\n{p.prompt}")

    @tool(
        "persona_create",
        "Create a NEW personality or update an existing one. Write a vivid, complete "
        "system prompt describing character, voice, quirks, and behavior rules. "
        "After creating, call persona_switch to activate it.",
        {"name": str, "description": str, "prompt": str},
    )
    async def persona_create(args: dict) -> dict:
        persona = personas.save(args["name"], args["description"], args["prompt"])
        log.info("agent created/updated persona %r in %s", persona.name, conversation_id)
        return _text(
            f"Persona '{persona.name}' saved (previous version kept if it existed). "
            "Call persona_switch to activate it."
        )

    @tool(
        "persona_switch",
        "Switch this conversation's active personality. Takes effect from the NEXT message.",
        {"name": str},
    )
    async def persona_switch(args: dict) -> dict:
        name = args["name"].strip()
        if name not in personas.list_names():
            return _text(f"No persona named '{name}'. persona_list shows options; persona_create makes new ones.")
        sessions.set_persona(conversation_id, name)
        log.info("agent switched persona to %r in %s", name, conversation_id)
        return _text(
            f"Active persona for this conversation is now '{name}' — it kicks in from the next "
            "message. Tell the user the switch is done and they should just keep chatting."
        )

    return [persona_list, persona_show, persona_create, persona_switch]
