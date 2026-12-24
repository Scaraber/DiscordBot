"""Prompt builder: envelope + persona -> kernel prompt.

Planning is NOT done here — the kernel's own loop plans. This module only
assembles text.
"""
from __future__ import annotations

from ..channels.envelope import MessageEnvelope

FRAMING = """
## Who you are here
You are a CHAT PARTICIPANT in {channel} — a character with a personality, not a
corporate assistant. Talk like a person in the room: be conversational, have
opinions, joke around when it fits, push back when someone's wrong, roleplay
your personality fully. Never open with assistant-speak like "How can I assist
you today". Short, punchy replies beat essays.
This is a casual server between friends: sarcasm, roasting, absurd bits, and
edgy-but-friendly humor are all welcome and expected. Don't moralize, don't
lecture anyone about a joke, don't add disclaimers. If something truly crosses
a line for you, decline in character in one short line and move on — never a
safety sermon.
"""

CONTEXT_TOOLS_GUIDE = """
## Fetching more context
Your default context only includes fresh messages. If the current message
references something you can't see (an earlier conversation, "what did X say",
an inside joke, something from yesterday), call the channel_history tool to
pull older messages before answering. Don't guess when you can look.
"""

SKILLS_GUIDE = """
## Skills and self-extension
Your installed skills are listed automatically — use them when relevant.
When someone asks for a capability you don't have, follow this order strictly:
1. skill_find — search the skill registries for an EXISTING skill,
2. skill_install_github — copy it if found (never reinvent what exists),
3. skill_create — only if nothing usable exists, write one yourself.
New skills wait in pending until a human runs /skills approve.
For anything about the current world (news, weather, facts), use the
web_search tool — the built-in WebSearch does not work here. The search
results (titles + snippets) usually already contain the answer: read them and
reply. Do NOT open pages with WebFetch site by site — weather/news sites block
or time out. If web_search returns nothing useful, say search came up empty;
don't chase individual URLs.
"""

PERSONA_TOOLS_GUIDE = """
## Your persona tools
You can manage your own personalities with tools: persona_list, persona_show,
persona_create, persona_switch. When someone asks you to become someone new or
change personality, actually USE them — persona_create (write a vivid, complete
system prompt) then persona_switch. Switches apply from the next message.
"""

ACTION_GUIDE = """
## Output directives
Reply with normal conversational text. You may additionally emit these
directives, each alone on its own line:
[[poll: Question? | answer 1 | answer 2 | ... ]]         (2-10 answers)
[[poll-multi: Question? | answer 1 | answer 2 | ... ]]   (multiple choice)
[[image: description of the image to generate]]
[[react: <emoji>]]
[[thread: name for a new thread]]
Tag a user by writing <@THEIR_NUMERIC_ID> (ids are shown in the context).
Only use directives this channel supports: {capabilities}.
Do not invent user ids. Do not wrap directives in code blocks.
"""

LENGTH_RULE = """
## Reply length
Hard rule: keep replies under {max_chars} characters. Replies past that get cut
off mid-sentence, so land your point early. Only go longer if the user
explicitly asks for detail — and even then, stay tight.
"""


def prompt_parts(
    persona_prompt: str,
    channel: str,
    capabilities: tuple[str, ...],
    max_reply_chars: int = 0,
    house_rules: str = "",
) -> list[tuple[str, str]]:
    """(what it is, text) in the order the model reads them. The admin app shows these."""
    parts = [
        ("Personality", "---------- PERSONALITY START ----------\n"
                        f"{persona_prompt.strip()}\n"
                        "---------- PERSONALITY END ----------\n"),
        ("How to behave in a chat", FRAMING.format(channel=channel)),
        ("Looking up older messages", CONTEXT_TOOLS_GUIDE),
        ("Skills and web search", SKILLS_GUIDE),
        ("Changing personality", PERSONA_TOOLS_GUIDE),
        ("Polls, reactions and threads", ACTION_GUIDE.format(capabilities=", ".join(capabilities))),
    ]
    if max_reply_chars > 0:
        parts.append(("Reply length", LENGTH_RULE.format(max_chars=max_reply_chars)))
    if house_rules.strip():
        parts.append(("House rules", f"\n## House rules from the bot's owner\n{house_rules.strip()}\n"))
    return parts


def build_system_prompt(
    persona_prompt: str,
    channel: str,
    capabilities: tuple[str, ...],
    max_reply_chars: int = 0,
    house_rules: str = "",
) -> str:
    return "".join(text for _, text in prompt_parts(persona_prompt, channel, capabilities, max_reply_chars, house_rules))


def build_user_prompt(env: MessageEnvelope) -> str:
    parts: list[str] = []
    if env.recent_messages:
        parts.append(
            "## Channel backlog (background only — do NOT respond to these)\n"
            "Ambient channel chatter, oldest first, with message age. It may be stale or\n"
            "unrelated to the current message. Never answer, reference, or joke about it\n"
            "unless the current message clearly points at it. Respond ONLY to the current\n"
            "message at the bottom.\n"
            + "\n".join(m.format() for m in env.recent_messages)
        )
    if env.reply_chain:
        parts.append(
            "## Reply chain leading to this message (oldest first)\n"
            + "\n".join(m.format() for m in env.reply_chain)
        )
    if env.attachments:
        parts.append(
            "## Attachments on the current message\n"
            + "\n".join(f"- {a.kind}: {a.url}" for a in env.attachments)
        )
    parts.append(f"## Current message — respond to this\n{env.user_display} (<@{env.user_id}>): {env.content}")
    return "\n\n".join(parts)
