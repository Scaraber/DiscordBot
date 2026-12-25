"""Back up and restore the bot's data folder (personas, skills, usage records).

    python -m discordbot.backup create                 # -> backups/discordbot-<UTC time>.tar.gz
    python -m discordbot.backup create --output DIR --keep 14
    python -m discordbot.backup restore FILE           # stop the bot first

Keys are never included: they live outside the data folder. Chat history is not
either, so that chats deleted in the admin app are gone everywhere. Restoring keeps the
replaced data next to it as `<data>.before-restore-<time>`.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import tarfile
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .config import DATA_DIR, REPO_ROOT

ARCHIVE_ROOT = "data"
# chats are private and expire; the other two are rewritten whenever the bot runs
SKIPPED = {Path("runtime") / name for name in ("chats.db", "status.json", "litellm.yaml")}
SKIPPED_FOLDER = Path("runtime") / "sandbox"      # downloaded again when it is missing
PREFIX = "discordbot-"
_SQLITE_HEADER = b"SQLite format 3\x00"
_SQLITE_SIDECARS = ("-wal", "-shm", "-journal")


def _is_sqlite(path: Path) -> bool:
    with path.open("rb") as file:
        return file.read(len(_SQLITE_HEADER)) == _SQLITE_HEADER


def _is_sidecar(path: Path) -> bool:
    for suffix in _SQLITE_SIDECARS:
        if path.name.endswith(suffix):
            database = path.with_name(path.name.removesuffix(suffix))
            return database.is_file() and _is_sqlite(database)
    return False


def _copy_database(source: Path, target: Path) -> None:
    """A plain copy of a database in use can be corrupt; SQLite's own backup is not."""
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)


def _timestamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")


def create(data_dir: Path, output_dir: Path, keep: int = 0) -> Path:
    """Archive data_dir; with keep > 0, delete all but the newest `keep` backups."""
    if not data_dir.is_dir():
        raise FileNotFoundError(f"no data folder at {data_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    archive = output_dir / f"{PREFIX}{_timestamp()}.tar.gz"
    with tempfile.TemporaryDirectory(dir=output_dir) as tmp:
        staged = Path(tmp) / ARCHIVE_ROOT
        staged.mkdir()
        for source in sorted(data_dir.rglob("*")):
            target = staged / source.relative_to(data_dir)
            if source.is_symlink():
                continue                          # may point outside the data folder
            relative = source.relative_to(data_dir)
            if relative in SKIPPED or relative.is_relative_to(SKIPPED_FOLDER):
                continue
            if source.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            elif source.is_file() and not _is_sidecar(source):
                target.parent.mkdir(parents=True, exist_ok=True)
                if _is_sqlite(source):
                    _copy_database(source, target)
                else:
                    shutil.copy2(source, target)
        partial = Path(tmp) / "partial.tar.gz"
        with tarfile.open(partial, "w:gz") as tar:
            tar.add(staged, arcname=ARCHIVE_ROOT)
        os.replace(partial, archive)              # a half-written backup never gets the real name
    if keep > 0:
        for old in sorted(output_dir.glob(f"{PREFIX}*.tar.gz"))[:-keep]:
            old.unlink()
    return archive


def restore(archive: Path, data_dir: Path) -> Path | None:
    """Replace data_dir with the archive's content; returns where the old data went."""
    data_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=data_dir.parent) as tmp:
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(tmp, filter="data")    # refuses paths and links that escape
        restored = Path(tmp) / ARCHIVE_ROOT
        if not restored.is_dir():
            raise ValueError(f"{archive} is not a bot backup")
        previous = None
        if data_dir.exists():
            previous = data_dir.with_name(f"{data_dir.name}.before-restore-{_timestamp()}")
            data_dir.rename(previous)
        try:
            restored.rename(data_dir)
        except OSError:
            if previous is not None:
                previous.rename(data_dir)
            raise
    return previous


def main() -> None:
    parser = argparse.ArgumentParser(prog="discordbot.backup", description="Back up or restore the bot's data")
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("create", help="write a new backup")
    make.add_argument("--output", type=Path, default=REPO_ROOT / "backups")
    make.add_argument("--keep", type=int, default=0, help="delete all but the newest N backups (0 = keep all)")
    load = commands.add_parser("restore", help="replace the data with a backup (stop the bot first)")
    load.add_argument("file", type=Path)
    args = parser.parse_args()

    if args.command == "create":
        print(create(DATA_DIR, args.output, args.keep))
        return
    try:
        previous = restore(args.file, DATA_DIR)
    except (OSError, ValueError, tarfile.TarError) as exc:
        raise SystemExit(f"[backup] restore failed, nothing was changed: {exc}") from None
    print(f"restored {args.file} into {DATA_DIR}")
    if previous is not None:
        print(f"the data it replaced is in {previous}")


if __name__ == "__main__":
    main()
