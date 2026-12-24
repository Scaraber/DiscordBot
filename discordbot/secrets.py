"""Keep keys out of places a chat participant can reach.

Secrets are environment variables whose name looks like one (DISCORD_TOKEN,
GOOGLE_API_KEY_1, LITELLM_MASTER_KEY, ...). They are hidden from the agent's
subprocess and masked in everything the bot says.
"""
from __future__ import annotations

import os
import re

_SECRET_NAME = re.compile(r"(^|_)(KEY|TOKEN|SECRET|PASSWORD)(_|$)", re.IGNORECASE)
_KEY_IN_URL = re.compile(r"([?&](?:key|api_key|token)=)[^&\s\"']+", re.IGNORECASE)
MIN_LENGTH = 8                    # shorter values would mask ordinary words


def secret_env_names() -> list[str]:
    return [name for name in os.environ if _SECRET_NAME.search(name)]


def redact(text: str) -> str:
    """Replace every known secret value in outgoing text."""
    values = {os.environ[name].strip() for name in secret_env_names()}
    for value in sorted((v for v in values if len(v) >= MIN_LENGTH), key=len, reverse=True):
        text = text.replace(value, "[hidden]")
    return _KEY_IN_URL.sub(r"\1[hidden]", text)
