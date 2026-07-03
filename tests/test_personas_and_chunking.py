from src.services.personas.store import PersonaStore


def test_persona_roundtrip_and_versioning(tmp_path):
    store = PersonaStore(tmp_path)
    store.save("dracula", "vampiric", "You are Dracula.")
    assert store.list_names() == ["dracula"]
    p = store.get("dracula")
    assert p.prompt == "You are Dracula."
    assert p.description == "vampiric"

    store.save("dracula", "vampiric v2", "You are Dracula, but polite.")
    assert (tmp_path / "dracula" / "PERSONA.md.v1").exists()
    assert "polite" in store.get("dracula").prompt


def test_missing_persona_falls_back(tmp_path):
    store = PersonaStore(tmp_path)
    p = store.get("nonexistent")
    assert p.name == "fallback" and p.prompt


def test_chunking_respects_limit_and_boundaries():
    from src.gateway.adapters.discord.renderer import chunk_text

    text = ("A paragraph of text that repeats. " * 40 + "\n\n") * 5
    chunks = chunk_text(text, limit=2000)
    assert all(len(c) <= 2000 for c in chunks)
    assert "".join(c.replace("\n", "").replace(" ", "") for c in chunks) == \
        text.replace("\n", "").replace(" ", "")


def test_short_text_single_chunk():
    from src.gateway.adapters.discord.renderer import chunk_text
    assert chunk_text("short") == ["short"]
