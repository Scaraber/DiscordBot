"""Edits the provider keys in the bot's .env file, leaving every other line alone."""
from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values

from .. import config
from ..models import find_keys
from ..settings import write_private

# Covers the formats providers use, and nothing .env would interpret (quotes, $, #, spaces).
_KEY_VALUE = re.compile(r"[A-Za-z0-9._:/+=~@-]{8,500}")


class KeyRejected(ValueError):
    """The message is shown on the page."""


def read_env() -> dict[str, str]:
    return {k: v or "" for k, v in dotenv_values(config.env_file()).items()}


def _private_file() -> Path:
    """Keys are only ever written to the private file. An .env in the project folder
    is copied over first, because the bot reads one file, not both."""
    private = config.PRIVATE_ENV_FILE
    if not private.exists():
        old = config.REPO_ROOT / ".env"
        write_private(private, old.read_text(encoding="utf-8-sig") if old.exists() else "")
    return private


def _write(name: str, value: str | None) -> None:
    path = _private_file()
    is_name = re.compile(rf"\s*(?:export\s+)?{re.escape(name)}\s*=")
    lines, done = [], False
    for line in path.read_text(encoding="utf-8").splitlines():
        if not is_name.match(line):
            lines.append(line)
        elif value is not None and not done:
            lines.append(f"{name}={value}")
            done = True
    if value is not None and not done:
        lines.append(f"{name}={value}")
    write_private(path, "\n".join(lines) + "\n")


def add_key(prefix: str, value: str) -> str:
    """Store a key under the next free name. Returns the name."""
    value = value.strip()
    if not _KEY_VALUE.fullmatch(value):
        raise KeyRejected("That doesn't look like an API key. Paste only the key itself.")
    env = read_env()
    if value in env.values():
        raise KeyRejected("That key is already saved.")
    names = [prefix] + [f"{prefix}_{n}" for n in range(1, 100)]
    name = next((n for n in names if not env.get(n, "").strip()), None)
    if name is None:
        raise KeyRejected("There are too many keys for this provider.")
    _write(name, value)
    return name


def remove_key(name: str) -> None:
    _write(name, None)


def is_provider_key(name: str, prefixes: list[str], env: Mapping[str, str]) -> bool:
    """Only provider keys can be touched from the page, never the Discord token."""
    return any(name in find_keys(prefix, env) for prefix in prefixes)
