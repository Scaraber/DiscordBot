import pytest

from discordbot.models import ModelsConfigError, PaidLimits, build_plan, find_keys, litellm_config, load_models
from discordbot.settings import Settings
from discordbot.usage import UsageLedger, report

PRICES = {"a/dear": {"input_cost_per_token": 3e-6, "output_cost_per_token": 9e-6},
          "b/cheap": {"input_cost_per_token": 1e-7, "output_cost_per_token": 5e-7}}


def catalog(**extra):
    return {"paid_daily_limit_usd": 1, "paid_monthly_limit_usd": 5, "providers": {
        "dear": {"key": "DEAR_KEY", "models": ["a/dear"]},
        "cheap": {"key": "CHEAP_KEY", "models": ["b/cheap"]},
        "gift": {"key": "GIFT_KEY", "free": True, "models": ["c/one", "c/two"]},
    }, **extra}


def test_numbered_keys_are_found_once():
    env = {"K_10": "j", "K_2": "b", "K": "a", "K_3": "b", "K_4": " ", "KX": "x", "K_1_OLD": "x"}
    assert find_keys("K", env) == ["K", "K_2", "K_10"]


def test_free_first_then_cheapest():
    env = {"DEAR_KEY": "1", "CHEAP_KEY": "2", "GIFT_KEY_1": "3", "GIFT_KEY_2": "4"}
    plan = build_plan(catalog(), env, PRICES)
    assert [(d.model, d.key_name, d.order) for d in plan.deployments] == [
        ("c/one", "GIFT_KEY_1", 1), ("c/one", "GIFT_KEY_2", 1), ("c/two", "GIFT_KEY_1", 2), ("c/two", "GIFT_KEY_2", 2),
        ("b/cheap", "CHEAP_KEY", 3), ("a/dear", "DEAR_KEY", 4)]


def test_config_holds_no_key_values():
    text = str(litellm_config(build_plan(catalog(), {"GIFT_KEY": "very-secret"}, PRICES)))
    assert "very-secret" not in text and "os.environ/GIFT_KEY" in text


def test_paid_needs_a_limit_and_a_price():
    plan = build_plan(catalog(paid_daily_limit_usd=0), {"DEAR_KEY": "1"}, PRICES)
    assert plan.usable == [] and "spending limit is 0" in plan.warnings[0]
    plan = build_plan(catalog(), {"DEAR_KEY": "1"}, {})
    assert plan.deployments == [] and "price is unknown" in plan.warnings[0]
    for bad in ("lots", -1, float("nan"), float("inf")):
        with pytest.raises(ModelsConfigError):
            build_plan(catalog(paid_daily_limit_usd=bad), {}, PRICES)


def test_switched_off_key_is_skipped():
    plan = build_plan(catalog(off_keys=["GIFT_KEY_1"]), {"GIFT_KEY_1": "1", "GIFT_KEY_2": "2"}, PRICES)
    assert {d.key_name for d in plan.deployments} == {"GIFT_KEY_2"}


def test_shipped_file_spends_nothing_and_page_settings_override_it():
    raw = load_models()
    env = {entry["key"]: name for name, entry in raw["providers"].items()}
    plan = build_plan(raw, env)
    assert len(plan.deployments) == 8                      # every paid model has a known price
    assert all(d.free for d in plan.usable)
    Settings(paid_daily_limit_usd=0.5).save()
    assert build_plan(load_models(), env).limits == PaidLimits(0.5, 5)


async def test_hook_records_cost_and_stops_paid_models_at_the_limit(tmp_path):
    from discordbot.proxy import UsageHook

    hook = UsageHook(UsageLedger(tmp_path / "u.db"))
    deployments = [{"model_info": {"id": f"{n}|m|K", "bot_free": n == "gift"}} for n in ("gift", "cheap")]

    async def allowed():
        return [d["model_info"]["id"][:5] for d in await hook.async_filter_deployments("m", deployments, None)]

    async def paid_call(cost):
        await hook.async_log_success_event({"litellm_params": {"metadata": deployments[1]}, "response_cost": cost},
                                           None, 0, 0)

    assert await allowed() == ["gift|"]                    # shipped limit is 0
    Settings(paid_daily_limit_usd=0.10, paid_monthly_limit_usd=5).save()
    assert await allowed() == ["gift|", "cheap"]
    await paid_call(0.06)
    assert await allowed() == ["gift|", "cheap"]
    await paid_call(0.06)
    assert await allowed() == ["gift|"]
    Settings(paid_daily_limit_usd=1, paid_monthly_limit_usd=0.12).save()
    assert await allowed() == ["gift|"]                    # the monthly limit holds too
    assert "$0.12 of $1.00" in report(hook.ledger, PaidLimits(1, 5))


async def test_paid_is_off_when_spending_cannot_be_checked(tmp_path):
    from discordbot.proxy import UsageHook

    Settings(paid_daily_limit_usd=1).save()
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"not a database" * 100)
    paid = [{"model_info": {"id": "p|m|K", "bot_free": False}}]
    assert await UsageHook(UsageLedger(broken)).async_filter_deployments("m", paid, None) == []


def test_env_file_reload(tmp_path, monkeypatch):
    import os

    from discordbot import config

    path = tmp_path / "home" / ".env"
    path.parent.mkdir()
    path.write_text("BOT_TEST_A_KEY=one\nBOT_TEST_OUTSIDE=file\n")
    monkeypatch.setenv("BOT_TEST_OUTSIDE", "outside")
    config.load_env()
    assert os.environ["BOT_TEST_A_KEY"] == "one" and os.environ["BOT_TEST_OUTSIDE"] == "outside"
    path.write_text("BOT_TEST_B_KEY=two\n")
    config.load_env()
    assert "BOT_TEST_A_KEY" not in os.environ and os.environ["BOT_TEST_B_KEY"] == "two"
    path.write_text("")
    config.load_env()
    assert "BOT_TEST_B_KEY" not in os.environ
