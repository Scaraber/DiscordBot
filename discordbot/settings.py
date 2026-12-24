"""Choices made in the admin app, in data/runtime/settings.json.

They override the defaults in config/*.yaml, so those files stay as written.
Read again whenever they are needed: the page runs in another process.
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .config import DATA_DIR

RUNTIME_DIR = DATA_DIR / "runtime"
SETTINGS_PATH = RUNTIME_DIR / "settings.json"


@dataclass
class Settings:
    paid_daily_limit_usd: float | None = None       # None = use the default from the config file
    paid_monthly_limit_usd: float | None = None
    user_limits: dict = field(default_factory=dict)     # any of config.UserLimitsConfig's fields
    default_persona: str = ""       # "" = the one in config.yaml
    max_reply_chars: int | None = None
    house_rules: str = ""           # the owner's own instructions, added to every prompt
    chat_days: int = 30             # how long the app keeps chats; 0 = not at all

    @classmethod
    def load(cls, path: Path | None = None) -> Settings:
        path = path or SETTINGS_PATH
        if not path.exists():
            return cls()
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls(**{k: v for k, v in raw.items() if k in cls.__dataclass_fields__})

    def save(self, path: Path | None = None) -> None:
        write_private(path or SETTINGS_PATH, json.dumps(asdict(self), indent=2) + "\n")


def write_private(path: Path, text: str) -> None:
    """Replace a file in one step, readable by its owner only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")   # created with mode 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def open_private_db(path: Path) -> sqlite3.Connection:
    """A database only its owner can read, where deleted rows are really erased."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
    db = sqlite3.connect(path, timeout=5)
    db.execute("PRAGMA secure_delete = ON")
    return db
