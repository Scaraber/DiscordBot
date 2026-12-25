"""Chat history for the admin app, in data/runtime/chats.db.

Keeps what people wrote to the bot and what it answered, not the rest of the
channel. Old messages are deleted after Settings.chat_days; 0 keeps nothing.
"""
from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .settings import RUNTIME_DIR, open_private_db

CHATS_DB = RUNTIME_DIR / "chats.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, conversation TEXT NOT NULL, title TEXT NOT NULL,
    user_id TEXT NOT NULL, user_name TEXT NOT NULL, text TEXT NOT NULL,
    persona TEXT NOT NULL, reply TEXT NOT NULL, ok INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS by_conversation ON messages (conversation, id);
"""


class ChatLog:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or CHATS_DB

    def _connect(self) -> sqlite3.Connection:
        db = open_private_db(self.path)
        db.row_factory = sqlite3.Row
        db.executescript(_SCHEMA)
        return db

    def add(self, *, conversation: str, title: str, user_id: str, user_name: str, text: str,
            persona: str, reply: str, ok: bool, keep_days: int) -> None:
        now = time.time()
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM messages WHERE ts < ?", (now - keep_days * 86400,))
            if keep_days > 0:
                db.execute("INSERT INTO messages (ts, conversation, title, user_id, user_name, text, persona, reply, ok) "
                           "VALUES (?,?,?,?,?,?,?,?,?)",
                           (now, conversation, title, user_id, user_name, text, persona, reply, ok))

    def prune(self, keep_days: int) -> None:
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM messages WHERE ts < ?", (time.time() - keep_days * 86400,))

    def conversations(self, search: str = "", limit: int = 200) -> list[dict]:
        """Newest first. With a search, only those where someone wrote it."""
        like = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        with closing(self._connect()) as db:
            return [dict(row) for row in db.execute(
                "SELECT m.conversation AS id, m.title, m.ts, m.user_name, m.text, m.persona, c.count FROM messages m "
                "JOIN (SELECT conversation, MAX(id) AS last, COUNT(*) AS count FROM messages "
                "      WHERE text LIKE ? ESCAPE '\\' OR reply LIKE ? ESCAPE '\\' OR user_name LIKE ? ESCAPE '\\' "
                "      GROUP BY conversation) c ON m.id = c.last ORDER BY m.id DESC LIMIT ?", (like, like, like, limit))]

    def messages(self, conversation: str, before: int | None = None, limit: int = 50) -> list[dict]:
        """One page, oldest first."""
        with closing(self._connect()) as db:
            rows = db.execute("SELECT id, ts, user_id, user_name, text, persona, reply, ok FROM messages "
                              "WHERE conversation = ? AND id < ? ORDER BY id DESC LIMIT ?",
                              (conversation, before or 1 << 62, limit)).fetchall()
        return [dict(row) for row in reversed(rows)]

    def per_day(self, since: float) -> list[float]:
        with closing(self._connect()) as db:
            return [row[0] for row in db.execute("SELECT ts FROM messages WHERE ts >= ?", (since,))]

    def per_persona(self) -> dict[str, int]:
        with closing(self._connect()) as db:
            return dict(db.execute("SELECT persona, COUNT(*) FROM messages GROUP BY persona").fetchall())

    def delete(self, conversation: str | None = None) -> None:
        """One conversation, or everything."""
        with closing(self._connect()) as db, db:
            if conversation is None:
                db.execute("DELETE FROM messages")
            else:
                db.execute("DELETE FROM messages WHERE conversation = ?", (conversation,))
