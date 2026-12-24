import pytest
from discordbot.kernel.mock_adapter import MockKernel

from discordbot.config import UserLimitsConfig
from discordbot.kernel.port import KernelEvent
from discordbot.limits import UserLimiter, status_message, units_for
from discordbot.settings import Settings
from tests.test_e2e_mock import make_env, make_orchestrator

HOUR = 3600


class Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def limiter(tmp_path):
    return UserLimiter(UserLimitsConfig(True, 3, 5, 5), tmp_path / "u.db", clock=Clock())


def test_window_refills_and_week_holds(limiter):
    start = limiter.clock.now
    assert [limiter.start("a", "Ann") for _ in range(3)] == [None] * 3
    full = limiter.start("a", "Ann")
    assert full.kind == "short" and full.ends == start + 5 * HOUR
    assert limiter.start("b", "Bob") is None                       # everyone has their own
    limiter.clock.now += 5 * HOUR
    assert limiter.start("a", "Ann") is None
    assert limiter.start("a", "Ann") is None
    full = limiter.start("a", "Ann")
    assert full.kind == "week" and full.ends == start + 7 * 24 * HOUR


def test_heavy_and_failed_messages(limiter):
    assert units_for(None) == units_for({"input_tokens": 3700, "output_tokens": 100}) == 1
    assert units_for({"input_tokens": 10_000, "output_tokens": 400}) == 2.4
    assert units_for({"input_tokens": 900_000}) == 10
    limiter.start("a", "Ann")
    limiter.finish("a", None, failed=True)
    assert limiter.status("a")[0].used == 0
    limiter.start("a", "Ann")
    limiter.finish("a", {"input_tokens": 15_000})
    assert limiter.status("a")[0].used == 3 and limiter.start("a", "Ann")


def test_reset_disable_and_edit(limiter):
    for user in ("a", "b"):
        for _ in range(3):
            limiter.start(user, user)
    limiter.reset("a")
    assert limiter.start("a", "a") is None and limiter.start("b", "b")
    limiter.reset()
    assert limiter.start("b", "b") is None
    Settings(user_limits={"messages": 1}).save()                   # edited on the page, live at once
    assert limiter.start("b", "b").limit == 1
    Settings(user_limits={"enabled": False}).save()
    assert limiter.start("b", "b") is None
    assert "no message limits" in status_message(limiter.config(), limiter.status("b"))


async def test_blocked_person_is_told_when_and_costs_nothing(tmp_path):
    orch, kernel, _ = make_orchestrator(tmp_path)
    orch.limiter = UserLimiter(UserLimitsConfig(True, 1, 5, 5), tmp_path / "u.db")
    await orch.handle(make_env("one"))
    calls = len(kernel.sent)
    actions = await orch.handle(make_env("two"))
    assert "write to me again" in actions[0].text and "<t:" in actions[0].text
    assert len(kernel.sent) == calls


async def test_failed_answer_is_refunded(tmp_path):
    class Broken(MockKernel):
        async def send(self, session, prompt):
            yield KernelEvent("error", text="429 quota")

    orch, _, _ = make_orchestrator(tmp_path, Broken())
    orch.limiter = UserLimiter(UserLimitsConfig(), tmp_path / "u.db")
    await orch.handle(make_env("one"))
    assert orch.limiter.status("42")[0].used == 0
