import os
import stat

import pytest

from discordbot import config, keystore
from discordbot.keystore import KeyStore, KeyStoreError, Rejected

SECRET = "AIza-very-secret-000001234"


def test_values_are_encrypted_and_only_the_list_in_use_is_loaded(tmp_path):
    store = KeyStore()
    first = store.add("GOOGLE_API_KEY", f" {SECRET}\n", 1, "mine")
    store.add("DISCORD_TOKEN", "discord-token-value")
    store.add_list("Spare")
    other = store.add("GROQ_API_KEY", "gsk_other_list", 2)
    assert SECRET.encode() not in store.path.read_bytes()
    if os.name != "nt":
        assert stat.S_IMODE(store.path.stat().st_mode) == 0o600
    assert KeyStore().load() == {first.name: SECRET, "DISCORD_TOKEN": "discord-token-value"}
    store.use_list(2)
    assert KeyStore().load() == {other.name: "gsk_other_list", "DISCORD_TOKEN": "discord-token-value"}
    store.switch(other.id, False)
    assert set(KeyStore().load()) == {"DISCORD_TOKEN"}
    store.add("DISCORD_TOKEN", "another-token-value")                  # there is only one
    assert KeyStore().load() == {"DISCORD_TOKEN": "another-token-value"}


def test_bad_input_is_refused():
    store = KeyStore()
    store.add("GROQ_API_KEY", SECRET, 1)
    for value in ("", "short", "abcdefgh\nDISCORD_TOKEN=x", "abc defgh", "${DISCORD_TOKEN}", "a" * 501, SECRET):
        with pytest.raises(Rejected):
            store.add("GROQ_API_KEY", value, 1)
    for args in (("DISCORD_TOKEN", SECRET + "x", 1), ("GROQ_API_KEY", SECRET + "x", None), ("GROQ_API_KEY", SECRET + "x", 9)):
        with pytest.raises(Rejected):
            store.add(*args)
    for change in (lambda: store.remove_list(1), lambda: store.use_list(9), lambda: store.add_list("main"),
                   lambda: store.add_list(" "), lambda: store.edit_list(1, "Main", "spend it all"), lambda: store.remove(99)):
        with pytest.raises(Rejected):
            change()
    assert len(store.keys()) == 1


def test_wrong_or_missing_master_key_never_replaces_the_old_one(tmp_path, monkeypatch):
    KeyStore().add("GROQ_API_KEY", SECRET, 1)
    monkeypatch.setattr(keystore, "_read_master", lambda: "x" * 48)
    with pytest.raises(KeyStoreError, match="does not fit"):
        KeyStore().load()
    monkeypatch.setattr(keystore, "_read_master", lambda: None)
    monkeypatch.setattr(keystore, "_create_master", lambda: pytest.fail("made a second master key"))
    with pytest.raises(KeyStoreError, match="missing"):
        KeyStore().add("GROQ_API_KEY", SECRET + "2", 1)


def test_moving_from_the_env_file(tmp_path):
    path = config.PRIVATE_ENV_FILE
    path.parent.mkdir(parents=True)
    path.write_text("# mine\nDISCORD_TOKEN=discord-token-value\nexport GOOGLE_API_KEY_1=google-key-1\n"
                    "GOOGLE_API_KEY_2=google-key-1\nOTHER=stays\n")
    assert KeyStore().move_from_env_file(["GOOGLE_API_KEY"]) == 2
    assert path.read_text() == "# mine\nOTHER=stays\n"
    assert set(KeyStore().load().values()) == {"discord-token-value", "google-key-1"}

    path.write_text("GOOGLE_API_KEY=not a key at all\n")
    with pytest.raises(Rejected, match="GOOGLE_API_KEY"):
        KeyStore().move_from_env_file(["GOOGLE_API_KEY"])
    assert path.read_text() == "GOOGLE_API_KEY=not a key at all\n"
