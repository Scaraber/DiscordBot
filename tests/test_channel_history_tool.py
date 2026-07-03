import pytest

from src.gateway.envelope import ContextMessage
from src.gateway.history import MAX_FETCH, HistoryRegistry
from src.services.context_tools import build_context_tools


def msg(content, age):
    return ContextMessage("NemoPants", "9", content, age_minutes=age)


@pytest.mark.asyncio
async def test_registry_fetch_and_cap():
    registry = HistoryRegistry()
    seen_limits = []

    async def fetcher(limit):
        seen_limits.append(limit)
        return [msg("old joke", 60 * 24 * 33), msg("newer", 5)]

    registry.register("discord:1:2", fetcher)
    out = await registry.fetch("discord:1:2", limit=30)
    assert len(out) == 2
    await registry.fetch("discord:1:2", limit=9999)
    assert seen_limits[-1] == MAX_FETCH                 # capped
    assert await registry.fetch("discord:other") is None  # unregistered


@pytest.mark.asyncio
async def test_registry_swallows_fetcher_errors():
    registry = HistoryRegistry()

    async def broken(limit):
        raise RuntimeError("discord exploded")

    registry.register("c", broken)
    assert await registry.fetch("c") == []


@pytest.mark.asyncio
async def test_channel_history_tool_output():
    registry = HistoryRegistry()

    async def fetcher(limit):
        return [msg("jama yamma", 60 * 24 * 33)]

    registry.register("discord:1:2", fetcher)
    (tool,) = build_context_tools(registry, "discord:1:2")
    assert tool.name == "channel_history"

    out = await tool.handler({"limit": 10})
    text = out["content"][0]["text"]
    assert "[33d ago] NemoPants" in text and "jama yamma" in text
    assert "Background only" in text                    # framing survives fetches

    (missing_tool,) = build_context_tools(registry, "discord:nope")
    out = await missing_tool.handler({})
    assert "isn't available" in out["content"][0]["text"]


def test_system_prompt_mentions_history_tool():
    from src.orchestrator.context_builder import build_system_prompt
    sp = build_system_prompt("p", "discord", ("text",))
    assert "channel_history" in sp
    assert "Don't guess when you can look" in sp
