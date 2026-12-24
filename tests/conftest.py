import pytest


@pytest.fixture(autouse=True)
def own_runtime_files(tmp_path, monkeypatch):
    """Tests must not read or write the real settings, usage, chats and keys."""
    runtime, home = tmp_path / "runtime", tmp_path / "home"
    monkeypatch.setattr("discordbot.settings.SETTINGS_PATH", runtime / "settings.json")
    for module in ("usage", "limits", "rotation"):
        monkeypatch.setattr(f"discordbot.{module}.USAGE_DB", runtime / "usage.db")
    monkeypatch.setattr("discordbot.chatlog.CHATS_DB", runtime / "chats.db")
    monkeypatch.setattr("discordbot.status.STATUS_PATH", runtime / "status.json")
    monkeypatch.setattr("discordbot.config.PRIVATE_ENV_FILE", home / ".env")
    # the server's way of handing over the master key works on every system
    (tmp_path / "credentials").mkdir()
    (tmp_path / "credentials" / "discord-bot-master").write_text("m" * 48)
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(tmp_path / "credentials"))
