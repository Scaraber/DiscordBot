"""What the key rotation learns from failures.

LiteLLM tries the next model when one fails, but it forgets quickly. This keeps
track of why a key failed and how long that will last, so that a used-up daily
quota or a rejected key is not tried again and again:

  busy         too many requests this minute: until the time the provider names,
               or 1 minute, doubling while it keeps failing (up to 30 minutes)
  daily quota  until the provider refills it
  no credit    an hour at a time
  rejected     an hour at a time

Stored in usage.db, so it survives restarts and the admin page can show it.
"""
from __future__ import annotations

import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .usage import USAGE_DB

MINUTE, HOUR, DAY = 60, 3600, 86400
MAX_BUSY = 30 * MINUTE

_SCHEMA = """CREATE TABLE IF NOT EXISTS resting (
    target TEXT PRIMARY KEY, reason TEXT NOT NULL, until REAL NOT NULL, strikes INTEGER NOT NULL)"""

_REJECTED = re.compile(r"api[ _]key not valid|invalid[ _]api[ _]key|api_key_invalid|incorrect api key|"
                       r"unauthorized|authentication|permission[ _]denied|key.{0,20}(expired|disabled|suspended|leaked)", re.I)
_NO_CREDIT = re.compile(r"insufficient[ _](balance|credit|quota|funds)|credit balance|payment required|"
                        r"billing.{0,30}(required|disabled|not active)", re.I)
_DAILY = re.compile(r"per[ _-]?day|\bdaily\b|\b[RT]PD\b|limit:? 0\b", re.I)
_LIMIT = re.compile(r"rate.?limit|quota|resource.?exhausted|too many requests", re.I)
_WAIT = re.compile(r"(?:try again in|retry (?:after|in)|retryDelay\W+)\s*((?:\d+(?:\.\d+)?\s*(?:ms|h|m|s)\w*\s*)+)", re.I)
_PART = re.compile(r"(\d+(?:\.\d+)?)\s*(ms|h|m|s)", re.I)


@dataclass(frozen=True)
class Failure:
    reason: str                   # "busy" | "daily quota" | "no credit" | "rejected"
    until: float
    whole_key: bool = False       # applies to every model of the key, not only this one


def _named_wait(text: str) -> float | None:
    match = _WAIT.search(text)
    if not match:
        return None
    unit = {"ms": 0.001, "s": 1, "m": MINUTE, "h": HOUR}
    return sum(float(n) * unit[u.lower()] for n, u in _PART.findall(match.group(1)))


def _next_midnight(now: float, provider_model: str) -> float:
    """Google refills at midnight in California, the others at midnight UTC."""
    zone = ZoneInfo("America/Los_Angeles") if provider_model.startswith("gemini/") else UTC
    local = datetime.fromtimestamp(now, zone)
    return datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), zone).timestamp()


def classify(status: int | None, text: str, model: str, now: float, strikes: int = 0) -> Failure | None:
    """None means the key is fine: a network problem, a too long prompt and the like."""
    if status == 402 or _NO_CREDIT.search(text):
        return Failure("no credit", now + HOUR, whole_key=True)
    if status in (401, 403) or (status == 400 and _REJECTED.search(text)):
        return Failure("rejected", now + HOUR, whole_key=True)
    if status != 429 and not (status is None and _LIMIT.search(text)):
        return None
    wait = _named_wait(text)
    if _DAILY.search(text):
        # Groq counts over a moving day and says how long to wait; Google's retryDelay is only
        # about the minute, even when the day is used up.
        if wait and not model.startswith("gemini/"):
            return Failure("daily quota", now + min(max(wait, MINUTE), DAY))
        return Failure("daily quota", _next_midnight(now, model))
    return Failure("busy", now + (min(max(wait, 5), HOUR) if wait else min(MINUTE * 2 ** strikes, MAX_BUSY)))


class RestingKeys:
    def __init__(self, path: Path | None = None, clock=time.time) -> None:
        self.path = path or USAGE_DB
        self.clock = clock

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=5)
        db.execute(_SCHEMA)
        return db

    @staticmethod
    def _targets(deployment_id: str) -> tuple[str, str]:
        return deployment_id, "key:" + deployment_id.rsplit("|", 1)[-1]

    def failed(self, deployment_id: str, status: int | None, text: str) -> Failure | None:
        one, whole = self._targets(deployment_id)
        with closing(self._connect()) as db, db:
            row = db.execute("SELECT strikes FROM resting WHERE target = ?", (one,)).fetchone()
            strikes = row[0] if row else 0
            failure = classify(status, text, deployment_id.split("|")[1], self.clock(), strikes)
            if failure:
                db.execute("INSERT OR REPLACE INTO resting VALUES (?,?,?,?)",
                           (whole if failure.whole_key else one, failure.reason, failure.until, strikes + 1))
        return failure

    def worked(self, deployment_id: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM resting WHERE target IN (?, ?)", self._targets(deployment_id))

    def now(self) -> dict[str, tuple[str, float]]:
        """Target -> (reason, until) of everything that rests at this moment."""
        with closing(self._connect()) as db:
            return {t: (r, u) for t, r, u in
                    db.execute("SELECT target, reason, until FROM resting WHERE until > ?", (self.clock(),))}

    def state(self, deployment_id: str, resting: dict | None = None) -> tuple[str, float] | None:
        resting = self.now() if resting is None else resting
        found = [resting[t] for t in self._targets(deployment_id) if t in resting]
        return max(found, key=lambda item: item[1]) if found else None

    def forget(self, key_name: str | None = None) -> None:
        """Try again now: one key, or all of them."""
        with closing(self._connect()) as db, db:
            if key_name is None:
                db.execute("DELETE FROM resting")
            else:
                db.execute("DELETE FROM resting WHERE target = ? OR target LIKE ?", (f"key:{key_name}", f"%|{key_name}"))
