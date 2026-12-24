"""Lets the admin app see whether the bot runs: a small file the bot refreshes."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from pathlib import Path

from .settings import RUNTIME_DIR, write_private

log = logging.getLogger(__name__)

STATUS_PATH = RUNTIME_DIR / "status.json"
EVERY = 10


def read_status() -> dict:
    """Empty if the bot is not running."""
    try:
        status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
        return status if time.time() - status["seen"] < 3 * EVERY else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _skills(folder: Path) -> list[tuple[str, int]]:
    return sorted((str(p), p.stat().st_mtime_ns) for p in folder.glob("*/SKILL.md"))


async def keep_current(details: Callable[[], dict], skills_folder: Path, reload_skills: Callable,
                       close_idle: Callable) -> None:
    """Refresh the status, and load skills that were approved or removed in the app.
    Also closes conversations nobody has used for a while."""
    started, seen = time.time(), _skills(skills_folder)
    try:
        while True:
            try:
                write_private(STATUS_PATH, json.dumps({"seen": time.time(), "started": started, **details()}))
                if (now := _skills(skills_folder)) != seen:
                    seen = now
                    await reload_skills()
                await close_idle()
            except Exception:  # noqa: BLE001 — never worth stopping the bot for
                log.exception("could not refresh the status")
            await asyncio.sleep(EVERY)
    finally:
        STATUS_PATH.unlink(missing_ok=True)
