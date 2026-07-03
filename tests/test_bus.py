import asyncio

import pytest

from src.bus import EventBus, Topics


@pytest.mark.asyncio
async def test_publish_reaches_all_subscribers():
    bus = EventBus()
    seen: list = []

    async def h1(payload):
        seen.append(("h1", payload))

    async def h2(payload):
        seen.append(("h2", payload))

    bus.subscribe(Topics.TURN_COMPLETED, h1)
    bus.subscribe(Topics.TURN_COMPLETED, h2)
    bus.publish(Topics.TURN_COMPLETED, {"x": 1})
    await bus.drain()
    assert ("h1", {"x": 1}) in seen and ("h2", {"x": 1}) in seen


@pytest.mark.asyncio
async def test_failing_handler_does_not_break_others():
    bus = EventBus()
    seen = []

    async def bad(_):
        raise RuntimeError("boom")

    async def good(_):
        seen.append(True)

    bus.subscribe("t", bad)
    bus.subscribe("t", good)
    bus.publish("t")
    await bus.drain()
    assert seen == [True]
