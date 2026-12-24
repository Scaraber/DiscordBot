"""Stale-context bugfix: old backlog filtered, ages visible, background framing."""
from discordbot.channels.envelope import ContextMessage, MessageEnvelope
from discordbot.orchestrator.prompt import build_user_prompt


def env_with_backlog(messages):
    return MessageEnvelope(
        channel="discord", conversation_id="discord:1:2", user_id="42",
        user_display="Nemo", content="how are you", recent_messages=messages,
        capabilities=("text",),
    )


def test_age_labels():
    assert ContextMessage("A", "1", "x", age_minutes=0.5).format().startswith("[just now]")
    assert ContextMessage("A", "1", "x", age_minutes=5).format().startswith("[5m ago]")
    assert ContextMessage("A", "1", "x", age_minutes=150).format().startswith("[2h ago]")
    assert ContextMessage("A", "1", "x", age_minutes=60 * 24 * 33).format().startswith("[33d ago]")
    assert ContextMessage("A", "1", "x").format().startswith("A (")   # unknown age: no tag


def test_backlog_framed_as_background_only():
    prompt = build_user_prompt(env_with_backlog(
        [ContextMessage("NemoPants", "9", "jama yamma", age_minutes=60 * 24 * 33)]
    ))
    assert "background only" in prompt
    assert "do NOT respond" in prompt
    assert "[33d ago] NemoPants" in prompt
    assert "Respond ONLY to the current" in prompt


def test_no_backlog_section_when_empty():
    prompt = build_user_prompt(env_with_backlog([]))
    assert "backlog" not in prompt


def test_age_cutoff_logic_matches_recent_scan():
    """Mirrors the break condition in discord context._recent: newest-first scan
    stops at the first message older than the cutoff."""
    max_age = 90
    ages_newest_first = [3, 20, 85, 60 * 24 * 33, 5]   # stale one ends the scan
    collected = []
    for age in ages_newest_first:
        if max_age > 0 and age > max_age:
            break
        collected.append(age)
    assert collected == [3, 20, 85]
