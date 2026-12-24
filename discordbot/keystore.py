"""Saved keys, encrypted, in ~/.discord-bot/keys.db.

Provider keys sit in named lists, and one list is in use at a time. The Discord
token and the web search key belong to no list. Values are encrypted with
AES-256-GCM; the master key that opens them is kept somewhere else:

  1. on a server: the systemd credential "discord-bot-master"
  2. on Windows and macOS: the system's own password store
  3. on a Linux desktop: ~/.config/discord-bot/master.key

This protects copies of the file (backups, synced folders, a stolen database). It
can't protect against malware running under your own account.
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import config

CREDENTIAL = "discord-bot-master"
SHARED = ("DISCORD_TOKEN", "TAVILY_API_KEY")          # one of each, used with every list
MODES = ("cheapest", "free_only")                     # free first, then cheapest paid | never paid
_FIRST_NUMBER = 1000                                  # keeps names apart from GOOGLE_API_KEY_1 in .env
# Covers the formats providers use, and nothing that could be mistaken for more than a key.
_VALUE = re.compile(r"[A-Za-z0-9._:/+=~@-]{8,500}")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS lists (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    mode TEXT NOT NULL DEFAULT 'cheapest', active INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT, list_id INTEGER REFERENCES lists(id),
    prefix TEXT NOT NULL, label TEXT NOT NULL, hint TEXT NOT NULL, secret BLOB NOT NULL,
    is_on INTEGER NOT NULL DEFAULT 1);
INSERT OR IGNORE INTO lists (id, name, active) VALUES (1, 'Main', 1);
"""


class KeyStoreError(RuntimeError):
    """The database can't be opened. The message says what to do."""


class Rejected(ValueError):
    """Bad input. The message is shown on the page."""


@dataclass(frozen=True)
class SavedKey:
    id: int
    list_id: int | None
    prefix: str
    label: str
    hint: str                     # last four characters
    on: bool

    @property
    def name(self) -> str:
        """The environment variable it is loaded into."""
        return self.prefix if self.list_id is None else f"{self.prefix}_{_FIRST_NUMBER + self.id}"


@dataclass(frozen=True)
class KeyList:
    id: int
    name: str
    mode: str
    active: bool


# ---------------------------------------------------------------- master key
def _desktop_file() -> Path:
    return Path.home() / ".config" / "discord-bot" / "master.key"


def _read_master() -> str | None:
    if folder := os.getenv("CREDENTIALS_DIRECTORY"):
        path = Path(folder) / CREDENTIAL
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
    if sys.platform != "linux":
        import keyring
        return keyring.get_password("discord-bot", "master")
    path = _desktop_file()
    return path.read_text(encoding="utf-8").strip() if path.exists() else None


def _create_master() -> str:
    value = secrets.token_urlsafe(48)
    if sys.platform != "linux":
        import keyring
        keyring.set_password("discord-bot", "master", value)
    else:
        from .settings import write_private
        write_private(_desktop_file(), value + "\n")
    return value


class KeyStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or config.PRIVATE_ENV_FILE.parent / "keys.db"
        self._cipher: AESGCM | None = None

    @property
    def exists(self) -> bool:
        return self.path.exists()

    def _connect(self) -> sqlite3.Connection:
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.close(os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600))
        db = sqlite3.connect(self.path, timeout=5)
        db.execute("PRAGMA secure_delete = ON")       # removed keys are overwritten, not just unlinked
        db.executescript(_SCHEMA)
        return db

    # ------------------------------------------------------------- encryption
    def _open(self, db: sqlite3.Connection) -> AESGCM:
        if self._cipher:
            return self._cipher
        check = db.execute("SELECT value FROM meta WHERE name = 'check'").fetchone()
        master = _read_master()
        if master is None:
            if check:                                 # never make a second one: it could not read the first's keys
                raise KeyStoreError("The master key for the saved keys is missing. Start this with the same user and "
                                    f"service as before, or delete {self.path} and enter the keys again.")
            master = _create_master()
        if len(master) < 32:
            raise KeyStoreError("The master key is too short. It needs at least 32 random characters.")
        cipher = AESGCM(hashlib.sha256(b"discord-bot keys v1" + master.encode()).digest())
        if check:
            try:
                self._decrypt(cipher, check[0], "check")
            except InvalidTag:
                raise KeyStoreError("The master key does not fit the saved keys. Put the old master key back, or "
                                    f"delete {self.path} and enter the keys again.") from None
        else:
            db.execute("INSERT INTO meta VALUES ('check', ?)", (self._encrypt(cipher, "ok", "check"),))
            db.commit()
        self._cipher = cipher
        return cipher

    @staticmethod
    def _encrypt(cipher: AESGCM, value: str, bound_to: str) -> bytes:
        nonce = os.urandom(12)
        return nonce + cipher.encrypt(nonce, value.encode(), bound_to.encode())

    @staticmethod
    def _decrypt(cipher: AESGCM, blob: bytes, bound_to: str) -> str:
        return cipher.decrypt(blob[:12], blob[12:], bound_to.encode()).decode()

    # ------------------------------------------------------------------- read
    def lists(self) -> list[KeyList]:
        with closing(self._connect()) as db:
            return [KeyList(i, n, m, bool(a)) for i, n, m, a in
                    db.execute("SELECT id, name, mode, active FROM lists ORDER BY id")]

    def active(self) -> KeyList:
        return next(entry for entry in self.lists() if entry.active)

    def keys(self) -> list[SavedKey]:
        with closing(self._connect()) as db:
            return [SavedKey(i, lst, p, lab, h, bool(on)) for i, lst, p, lab, h, on in
                    db.execute("SELECT id, list_id, prefix, label, hint, is_on FROM keys ORDER BY id")]

    def load(self) -> dict[str, str]:
        """Variable name -> value, for the list in use plus the shared keys."""
        active = self.active().id
        wanted = [k for k in self.keys() if k.on and k.list_id in (active, None)]
        if not wanted:
            return {}
        with closing(self._connect()) as db:
            cipher = self._open(db)
            blobs = dict(db.execute("SELECT id, secret FROM keys").fetchall())
            return {k.name: self._decrypt(cipher, blobs[k.id], k.prefix) for k in wanted}

    # ------------------------------------------------------------------ write
    def add(self, prefix: str, value: str, list_id: int | None = None, label: str = "") -> SavedKey:
        value, label = value.strip(), " ".join(label.split())[:60]
        if not _VALUE.fullmatch(value):
            raise Rejected("That doesn't look like a key. Paste only the key itself.")
        if (list_id is None) != (prefix in SHARED):
            raise Rejected("Choose a key list.")
        with closing(self._connect()) as db, db:
            if list_id is not None and not db.execute("SELECT 1 FROM lists WHERE id = ?", (list_id,)).fetchone():
                raise Rejected("That key list no longer exists.")
            cipher = self._open(db)
            for blob, in db.execute("SELECT secret FROM keys WHERE prefix = ? AND list_id = ?", (prefix, list_id)):
                if self._decrypt(cipher, blob, prefix) == value:
                    raise Rejected("That key is already in this list.")
            if list_id is None:                       # there is only one Discord token: replace it
                db.execute("DELETE FROM keys WHERE prefix = ?", (prefix,))
            row = db.execute("INSERT INTO keys (list_id, prefix, label, hint, secret) VALUES (?,?,?,?,?)",
                             (list_id, prefix, label, value[-4:], self._encrypt(cipher, value, prefix)))
            return SavedKey(row.lastrowid, list_id, prefix, label, value[-4:], True)

    def _change(self, sql: str, args: tuple, missing: str) -> None:
        with closing(self._connect()) as db, db:
            if db.execute(sql, args).rowcount == 0:
                raise Rejected(missing)

    def remove(self, key_id: int) -> None:
        self._change("DELETE FROM keys WHERE id = ?", (key_id,), "That key was already removed.")

    def switch(self, key_id: int, on: bool) -> None:
        self._change("UPDATE keys SET is_on = ? WHERE id = ?", (on, key_id), "That key no longer exists.")

    @staticmethod
    def _list_name(name: str) -> str:
        name = " ".join(name.split())
        if not 1 <= len(name) <= 40:
            raise Rejected("Give the list a name of up to 40 characters.")
        return name

    def add_list(self, name: str) -> None:
        try:
            self._change("INSERT INTO lists (name) VALUES (?)", (self._list_name(name),), "")
        except sqlite3.IntegrityError:
            raise Rejected("There is already a list with that name.") from None

    def edit_list(self, list_id: int, name: str, mode: str) -> None:
        if mode not in MODES:
            raise Rejected("Unknown way of using the list.")
        try:
            self._change("UPDATE lists SET name = ?, mode = ? WHERE id = ?", (self._list_name(name), mode, list_id),
                         "That key list no longer exists.")
        except sqlite3.IntegrityError:
            raise Rejected("There is already a list with that name.") from None

    def use_list(self, list_id: int) -> None:
        if list_id not in [entry.id for entry in self.lists()]:
            raise Rejected("That key list no longer exists.")
        self._change("UPDATE lists SET active = (id = ?)", (list_id,), "")

    def remove_list(self, list_id: int) -> None:
        if self.active().id == list_id:
            raise Rejected("This list is in use. Switch to another one first.")
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM keys WHERE list_id = ?", (list_id,))
            db.execute("DELETE FROM lists WHERE id = ?", (list_id,))

    # --------------------------------------------------------- moving from .env
    def move_from_env_file(self, prefixes: list[str]) -> int:
        """Take the known keys out of the .env file and save them here. A line is
        only removed after its key was saved and read back."""
        from .models import find_keys
        from .settings import write_private

        path = config.env_file()
        env = config.read_env_file()
        active = self.active().id
        moved: dict[str, str] = {}
        for prefix in dict.fromkeys([*SHARED, *prefixes]):
            shared = prefix in SHARED
            for name in ([prefix] if shared and env.get(prefix, "").strip() else find_keys(prefix, env)):
                try:
                    self.add(prefix, env[name], None if shared else active, "" if shared else "from .env")
                except Rejected as exc:
                    if "already" not in str(exc):
                        raise Rejected(f"{name} in {path} doesn't look like a key. Fix or remove it first.") from None
                moved[name] = env[name].strip()
        if not moved:
            return 0
        saved = KeyStore(self.path).load().values()
        off = {k.prefix for k in self.keys() if not k.on}
        gone = {n for n, v in moved.items() if v in saved or any(n.startswith(p) for p in off)}
        same = {n for n, v in env.items() if v.strip() in {moved[g] for g in gone}}     # copies of the same key
        line_name = re.compile(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
        kept = [line for line in path.read_text(encoding="utf-8-sig").splitlines()
                if not ((m := line_name.match(line)) and m.group(1) in gone | same)]
        write_private(path, "\n".join(kept) + "\n")
        return len(gone)

