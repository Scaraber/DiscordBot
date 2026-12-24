import pytest


@pytest.fixture(autouse=True)
def own_runtime_files(tmp_path, monkeypatch):
    """Tests must not read or write the real settings, usage and key files."""
    monkeypatch.setattr("src.settings.SETTINGS_PATH", tmp_path / "runtime" / "settings.json")
    monkeypatch.setattr("src.usage.USAGE_DB", tmp_path / "runtime" / "usage.db")
    monkeypatch.setattr("src.limits.USAGE_DB", tmp_path / "runtime" / "usage.db")
    monkeypatch.setattr("src.config.PRIVATE_ENV_FILE", tmp_path / "home" / ".env")
