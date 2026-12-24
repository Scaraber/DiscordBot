"""Fair use per person: an allowance that refills after a few hours, plus a weekly
one, like the chat apps have.

A window starts with a person's first message and refills completely when it ends.
An ordinary message counts as 1; heavier ones count by the tokens they used, up to
MAX_UNITS. Kept in usage.db, so a restart does not refill anyone.
"""
from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import UserLimitsConfig
from .settings import Settings
from .usage import USAGE_DB

WEEK = 7 * 86400
TOKENS_PER_UNIT = 5000            # an ordinary message with the bot's instructions
MAX_UNITS = 10

_SCHEMA = """
CREATE TABLE IF NOT EXISTS user_windows (
    user_id TEXT NOT NULL, kind TEXT NOT NULL, started REAL NOT NULL, used REAL NOT NULL,
    PRIMARY KEY (user_id, kind));
CREATE TABLE IF NOT EXISTS user_names (user_id TEXT PRIMARY KEY, name TEXT NOT NULL);
"""


@dataclass(frozen=True)
class Window:
    kind: str                     # "short" | "week"
    used: float
    limit: int
    ends: float                   # unix time; only meaningful when used > 0

    @property
    def full(self) -> bool:
        return self.used >= self.limit


def units_for(usage: dict | None) -> float:
    """How much of the allowance one answer uses. Output costs providers about five
    times as much as input, and repeated (cached) input a tenth."""
    usage = usage or {}
    tokens = ((usage.get("input_tokens") or 0) + (usage.get("cache_creation_input_tokens") or 0)
              + 0.1 * (usage.get("cache_read_input_tokens") or 0) + 5 * (usage.get("output_tokens") or 0))
    return round(min(MAX_UNITS, max(1.0, tokens / TOKENS_PER_UNIT)), 1)


class UserLimiter:
    def __init__(self, defaults: UserLimitsConfig | None = None, path: Path | None = None,
                 settings_path: Path | None = None, clock=time.time) -> None:
        self.defaults = defaults or UserLimitsConfig()
        self.path = path or USAGE_DB
        self.settings_path = settings_path
        self.clock = clock

    def config(self) -> UserLimitsConfig:
        changed = {k: v for k, v in Settings.load(self.settings_path).user_limits.items()
                   if k in UserLimitsConfig.__dataclass_fields__}
        return UserLimitsConfig(**{**asdict(self.defaults), **changed})

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=5)
        db.executescript(_SCHEMA)
        return db

    def _windows(self, db: sqlite3.Connection, user_id: str, cfg: UserLimitsConfig) -> list[Window]:
        rows = {kind: (started, used) for kind, started, used in
                db.execute("SELECT kind, started, used FROM user_windows WHERE user_id = ?", (user_id,))}
        now, windows = self.clock(), []
        for kind, length, limit in (("short", cfg.window_hours * 3600, cfg.messages),
                                    ("week", WEEK, cfg.weekly_messages)):
            started, used = rows.get(kind, (now, 0.0))
            if now >= started + length:
                started, used = now, 0.0
            windows.append(Window(kind, used, limit, started + length))
        return windows

    def _add(self, db: sqlite3.Connection, user_id: str, units: float, cfg: UserLimitsConfig) -> None:
        lengths = {"short": cfg.window_hours * 3600, "week": WEEK}
        for w in self._windows(db, user_id, cfg):
            db.execute("INSERT OR REPLACE INTO user_windows VALUES (?,?,?,?)",
                       (user_id, w.kind, w.ends - lengths[w.kind], max(0.0, w.used + units)))

    def start(self, user_id: str, name: str) -> Window | None:
        """Count one message. Returns the used-up window instead if there is none left."""
        cfg = self.config()
        if not cfg.enabled:
            return None
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            full = [w for w in self._windows(db, user_id, cfg) if w.full]
            if full:
                return max(full, key=lambda w: w.ends)
            db.execute("INSERT OR REPLACE INTO user_names VALUES (?,?)", (user_id, name))
            self._add(db, user_id, 1.0, cfg)
        return None

    def finish(self, user_id: str, usage: dict | None, *, failed: bool = False) -> None:
        """Correct the 1 counted by start(): refund a failed answer, add for a heavy one."""
        cfg = self.config()
        extra = -1.0 if failed else units_for(usage) - 1.0
        if not cfg.enabled or not extra:
            return
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._add(db, user_id, extra, cfg)

    def status(self, user_id: str) -> list[Window]:
        with closing(self._connect()) as db:
            return self._windows(db, user_id, self.config())

    def users(self) -> list[tuple[str, str, list[Window]]]:
        """(id, name, windows) of everyone with something used, most used first."""
        cfg = self.config()
        with closing(self._connect()) as db:
            people = [(uid, name, self._windows(db, uid, cfg)) for uid, name in
                      db.execute("SELECT user_id, name FROM user_names").fetchall()]
        return sorted((p for p in people if any(w.used for w in p[2])), key=lambda p: -p[2][1].used)

    def reset(self, user_id: str | None = None) -> None:
        """Refill one person's allowance, or everyone's."""
        with closing(self._connect()) as db, db:
            if user_id is None:
                db.execute("DELETE FROM user_windows")
            else:
                db.execute("DELETE FROM user_windows WHERE user_id = ?", (user_id,))


def blocked_message(window: Window) -> str:
    when = int(window.ends)       # Discord shows <t:...> in each reader's own time zone
    if window.kind == "week":
        return f"You've used up your messages for this week. You can write to me again on <t:{when}:F> (<t:{when}:R>)."
    return f"You've used up your messages for now. You can write to me again at <t:{when}:t> (<t:{when}:R>)."


def status_message(cfg: UserLimitsConfig, windows: list[Window]) -> str:
    if not cfg.enabled:
        return "There are no message limits right now."
    lines = []
    for w in windows:
        name = "This week" if w.kind == "week" else f"This {cfg.window_hours:g}-hour window"
        refill = f", refills <t:{int(w.ends)}:R>" if w.used else ""
        lines.append(f"{name}: {min(w.used, w.limit):.0f} of {w.limit} messages used{refill}")
    return "\n".join(lines) + "\nLong chats and web searches count as more than one message."
