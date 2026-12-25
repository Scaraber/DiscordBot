import io
import sqlite3
import tarfile
from contextlib import closing
from pathlib import Path

import pytest

from discordbot.backup import create, restore


def make_data(root: Path) -> Path:
    data = root / "data"
    (data / "personas" / "pirate").mkdir(parents=True)
    (data / "personas" / "pirate" / "PERSONA.md").write_text("arr", encoding="utf-8")
    (data / "skillpack" / "pending").mkdir(parents=True)
    return data


def test_round_trip_keeps_replaced_data(tmp_path):
    data = make_data(tmp_path)
    archive = create(data, tmp_path / "backups")
    persona = data / "personas" / "pirate" / "PERSONA.md"
    persona.write_text("changed", encoding="utf-8")

    previous = restore(archive, data)

    assert persona.read_text(encoding="utf-8") == "arr"
    assert (data / "skillpack" / "pending").is_dir()
    assert (previous / "personas" / "pirate" / "PERSONA.md").read_text(encoding="utf-8") == "changed"


def test_database_in_use_is_backed_up_whole(tmp_path):
    data = make_data(tmp_path)
    with closing(sqlite3.connect(data / "usage.db")) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE usage (cost REAL)")
        db.execute("INSERT INTO usage VALUES (0.5)")
        db.commit()                                # still only in usage.db-wal
        archive = create(data, tmp_path / "backups")
    with tarfile.open(archive) as tar:
        assert "data/usage.db-wal" not in tar.getnames()

    restore(archive, data)
    with closing(sqlite3.connect(data / "usage.db")) as db:
        assert db.execute("SELECT cost FROM usage").fetchall() == [(0.5,)]


def test_keep_deletes_oldest_only(tmp_path):
    data = make_data(tmp_path)
    made = [create(data, tmp_path / "backups", keep=2) for _ in range(3)]
    assert sorted((tmp_path / "backups").iterdir()) == made[1:]


@pytest.mark.parametrize("member", ["other/file", "../escaped"])
def test_bad_archive_changes_nothing(tmp_path, member):
    data = make_data(tmp_path)
    bad = tmp_path / "bad.tar.gz"
    with tarfile.open(bad, "w:gz") as tar:
        info = tarfile.TarInfo(member)
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    with pytest.raises((ValueError, tarfile.TarError)):
        restore(bad, data)
    assert (data / "personas" / "pirate" / "PERSONA.md").exists()
    assert not (tmp_path / "escaped").exists()


def test_chats_are_left_out(tmp_path):
    data = make_data(tmp_path)
    (data / "runtime").mkdir()
    (data / "runtime" / "settings.json").write_text("{}", encoding="utf-8")
    with closing(sqlite3.connect(data / "runtime" / "chats.db")) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE messages (text TEXT)")
        db.commit()
        archive = create(data, tmp_path / "backups")
    with tarfile.open(archive) as tar:
        names = [name for name in tar.getnames() if name.startswith("data/runtime/")]
    assert names == ["data/runtime/settings.json"]


def test_the_code_sandbox_is_left_out(tmp_path):
    data = make_data(tmp_path)
    (data / "runtime" / "sandbox" / "3").mkdir(parents=True)
    (data / "runtime" / "sandbox" / "3" / "python.wasm").write_bytes(b"big")
    with tarfile.open(create(data, tmp_path / "backups")) as tar:
        assert not [name for name in tar.getnames() if "sandbox" in name]
