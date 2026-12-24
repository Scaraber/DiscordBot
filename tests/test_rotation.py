import asyncio
import json
from datetime import UTC, datetime

import pytest

from discordbot.models import Deployment
from discordbot.rotation import RestingKeys, classify
from discordbot.rotator import Rotator
from discordbot.usage import UsageLedger

NOW = datetime(2026, 12, 24, 12, tzinfo=UTC).timestamp()
HOUR = 3600


@pytest.mark.parametrize("status, text, model, reason, wait", [
    (429, "rate limit", "groq/x", "busy", 60),
    (429, "Please try again in 7m30.5s", "groq/x", "busy", 450.5),
    (429, "tokens per day (TPD): try again in 2h5m", "groq/x", "daily quota", 7500),
    (429, 'GenerateRequestsPerDay "retryDelay": "31s"', "gemini/x", "daily quota", 20 * HOUR),   # midnight in California
    (429, "free-models-per-day", "openrouter/x", "daily quota", 12 * HOUR),
    (402, "", "deepseek/x", "no credit", HOUR),
    (400, "API key not valid", "gemini/x", "rejected", HOUR),
    (401, "", "groq/x", "rejected", HOUR),
    (503, "", "groq/x", "down", 60),
])
def test_why_a_key_failed_and_for_how_long(status, text, model, reason, wait):
    failure = classify(status, text, model, NOW)
    assert failure.reason == reason and failure.until - NOW == pytest.approx(wait)


def test_the_request_being_wrong_is_not_the_keys_fault():
    assert classify(400, "prompt is too long", "groq/x", NOW) is None
    assert classify(413, "too large", "groq/x", NOW) is None


def test_resting_grows_and_ends(tmp_path):
    clock = [NOW]
    resting = RestingKeys(tmp_path / "u.db", clock=lambda: clock[0])
    waits = [resting.failed("p|groq/x|K", 429, "").until - NOW for _ in range(3)]
    assert waits == [60, 120, 240]
    assert resting.state("p|groq/y|K") is None                     # another model of the same key
    resting.failed("p|groq/x|K", 401, "")
    assert resting.state("p|groq/y|K")[0] == "rejected"            # a bad key is bad for all its models
    clock[0] += 2 * HOUR
    assert resting.state("p|groq/x|K") is None


# ------------------------------------------------------------------ rotator
def deployment(name, free=True, order=1, longest=0):
    return Deployment(name, f"{name}/m", f"{name.upper()}_KEY", free, order, {}, longest)


class Providers:
    """Stands in for LiteLLM: answers for each provider as told."""

    def __init__(self, answers):
        self.answers, self.asked = answers, []

    async def __call__(self, scope, receive, send):
        model = json.loads((await receive())["body"])["model"]
        name = model.split("/")[1].split("|")[0]
        self.asked.append(name)
        status, *parts = self.answers[name]
        await send({"type": "http.response.start", "status": status, "headers": []})
        for part in parts:
            await send({"type": "http.response.body", "body": part, "more_body": True})
        await send({"type": "http.response.body", "body": b""})


async def ask(rotator, key="master", text="hi"):
    body = json.dumps({"model": "chat-default", "messages": [{"role": "user", "content": text}]}).encode()
    sent = []

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        sent.append(message)
    await rotator({"type": "http", "path": "/v1/messages", "headers": [(b"x-api-key", key.encode())]}, receive, send)
    return sent[0]["status"], b"".join(m.get("body", b"") for m in sent[1:])


GOOD = b"event: content_block_delta\ndata: {}\n\n"
LATE_ERROR = b'event: message_start\ndata: {}\n\nevent: error\ndata: {"type": "rate_limit_error"}\n\n'


def make(tmp_path, answers, deployments, may_spend=lambda: True):
    providers = Providers(answers)
    return providers, Rotator(providers, deployments, "master", may_spend,
                              UsageLedger(tmp_path / "u.db"), RestingKeys(tmp_path / "u.db"))


async def test_the_next_one_answers_within_the_same_request(tmp_path):
    providers, rotator = make(
        tmp_path, {"bad": (401, b"no"), "late": (200, LATE_ERROR), "good": (200, GOOD, b"rest")},
        [deployment("bad", order=1), deployment("late", order=2), deployment("good", order=3)])
    assert await ask(rotator) == (200, GOOD + b"rest")              # nothing of the failures leaks through
    assert providers.asked == ["bad", "late", "good"]
    await ask(rotator)
    assert providers.asked[3:] == ["good"]                          # the others rest now


async def test_paid_only_when_free_ones_fail_and_within_the_cap(tmp_path):
    allowed = [False]
    providers, rotator = make(tmp_path, {"free": (500, b""), "paid": (200, GOOD)},
                              [deployment("free"), deployment("paid", free=False, order=2)], lambda: allowed[0])
    status, body = await ask(rotator)
    assert status == 429 and b"No AI model can answer" in body and providers.asked == ["free"]
    allowed[0] = True
    assert (await ask(rotator))[0] == 200


async def test_long_chats_skip_models_with_little_room(tmp_path):
    providers, rotator = make(tmp_path, {"small": (200, GOOD), "big": (200, GOOD)},
                              [deployment("small", longest=1000), deployment("big", order=2)])
    await ask(rotator, text="word " * 2000)
    await ask(rotator)
    assert providers.asked == ["big", "small"]


async def test_a_silent_provider_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr("discordbot.rotator.FIRST_ANSWER_SECONDS", 0.05)
    providers, rotator = make(tmp_path, {"good": (200, GOOD)}, [deployment("silent"), deployment("good", order=2)])
    real = rotator.app

    async def app(scope, receive, send):
        message = await receive()
        if b"silent" in message["body"]:
            await asyncio.sleep(10)

        async def again():
            return message
        await real(scope, again, send)
    rotator.app = app
    assert (await ask(rotator))[0] == 200


async def test_strangers_do_not_get_a_key(tmp_path):
    seen = []

    async def litellm(scope, receive, send):
        seen.append(json.loads((await receive())["body"])["model"])
        await send({"type": "http.response.start", "status": 401})
    _, rotator = make(tmp_path, {}, [deployment("good")])
    rotator.app = litellm
    assert (await ask(rotator, key="guess"))[0] == 401
    assert seen == ["chat-default"]                                 # passed on unchanged, LiteLLM refuses it
