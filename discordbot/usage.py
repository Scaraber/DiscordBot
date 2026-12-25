"""Usage ledger: one row per model call, in data/runtime/usage.db.

The proxy process writes it and the bot reads it. Rows hold token counts and
costs, never message text or key values.
"""
from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .models import PaidLimits
from .settings import RUNTIME_DIR

USAGE_DB = RUNTIME_DIR / "usage.db"

_SCHEMA = """CREATE TABLE IF NOT EXISTS calls (
    ts REAL NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL, key_name TEXT NOT NULL,
    free INTEGER NOT NULL, ok INTEGER NOT NULL,
    tokens_in INTEGER NOT NULL, tokens_out INTEGER NOT NULL,
    list_usd REAL NOT NULL)"""   # list_usd: the provider's normal price, also for free calls


@dataclass(frozen=True)
class UsageRow:
    provider: str
    model: str
    free: bool
    calls: int
    failed: int
    tokens_in: int
    tokens_out: int
    list_usd: float


def day_start() -> float:
    return datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def month_start() -> float:
    return datetime.fromtimestamp(day_start()).astimezone().replace(day=1).timestamp()


class UsageLedger:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or USAGE_DB

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=5)
        db.execute(_SCHEMA)
        return db

    def record(self, deployment_id: str, *, free: bool, ok: bool,
               tokens_in: int = 0, tokens_out: int = 0, list_usd: float = 0.0) -> None:
        provider, model, key_name = deployment_id.split("|", 2)
        with closing(self._connect()) as db, db:
            db.execute("INSERT INTO calls VALUES (?,?,?,?,?,?,?,?,?)",
                       (time.time(), provider, model, key_name, free, ok, tokens_in, tokens_out, list_usd))

    def paid_since(self, since: float) -> float:
        with closing(self._connect()) as db:
            return db.execute("SELECT COALESCE(SUM(list_usd), 0) FROM calls WHERE free = 0 AND ts >= ?",
                              (since,)).fetchone()[0]

    def within(self, limits: PaidLimits) -> bool:
        """May another paid request be made?"""
        return (limits.allow_paid and self.paid_since(day_start()) < limits.daily_usd
                and self.paid_since(month_start()) < limits.monthly_usd)

    def keys_since(self, since: float) -> dict[str, tuple[int, float | None]]:
        """Key name -> (answers, time of the last one)."""
        with closing(self._connect()) as db:
            return {name: (count, last) for name, count, last in db.execute(
                "SELECT key_name, COUNT(*), MAX(ts) FROM calls WHERE ok AND ts >= ? GROUP BY key_name", (since,))}

    def calls_since(self, since: float) -> list[tuple[float, bool, float]]:
        """(time, free, list price) of every answer."""
        with closing(self._connect()) as db:
            return [(ts, bool(free), usd) for ts, free, usd in
                    db.execute("SELECT ts, free, list_usd FROM calls WHERE ok AND ts >= ?", (since,))]

    def rows_since(self, since: float) -> list[UsageRow]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT provider, model, free, SUM(ok), SUM(1 - ok), SUM(tokens_in), SUM(tokens_out), SUM(list_usd) "
                "FROM calls WHERE ts >= ? GROUP BY provider, model, free ORDER BY free DESC, SUM(ok) DESC",
                (since,)).fetchall()
        return [UsageRow(r[0], r[1], bool(r[2]), *r[3:]) for r in rows]


def _money(usd: float) -> str:
    return f"${usd:.2f}" if usd == 0 or usd >= 0.1 else f"${usd:.4f}"


def report(ledger: UsageLedger, limits: PaidLimits) -> str:
    """Plain text for /usage in the terminal."""
    today = day_start()
    lines = [f"Paid today: {_money(ledger.paid_since(today))} of {_money(limits.daily_usd)} allowed, "
             f"this month: {_money(ledger.paid_since(month_start()))} of {_money(limits.monthly_usd)}"]
    for title, since in (("Today", today), ("Last 30 days", today - 29 * 86400)):
        rows = ledger.rows_since(since)
        if not rows:
            lines.append(f"{title}: no calls yet")
            continue
        spent = sum(r.list_usd for r in rows if not r.free)
        saved = sum(r.list_usd for r in rows if r.free)
        lines.append(f"{title}: spent {_money(spent)}, free calls would have cost {_money(saved)}")
        for r in rows:
            failed = f", {r.failed} failed" if r.failed else ""
            cost = "free" if r.free else _money(r.list_usd)
            lines.append(f"- {r.provider} {r.model.rsplit('/', 1)[-1]}: {r.calls} calls{failed}, "
                         f"{r.tokens_in:,} in / {r.tokens_out:,} out, {cost}")
    return "\n".join(lines)
