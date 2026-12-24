"""Starts the LiteLLM proxy with the keys found in .env:  python -m discordbot.proxy

The bot starts this by itself; run it by hand to see the proxy's output.
Also holds the hook LiteLLM calls to record what each answer cost.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import yaml

os.environ.setdefault("DEFAULT_MAX_RETRIES", "0")    # rotator.py decides what to try next
os.environ.setdefault("DISABLE_ADMIN_UI", "True")
from litellm.integrations.custom_logger import CustomLogger  # noqa: E402

from .config import load_config
from .models import build_plan, litellm_config, load_models, paid_limits
from .rotation import RestingKeys
from .rotator import Rotator
from .settings import RUNTIME_DIR, write_private
from .usage import UsageLedger

log = logging.getLogger(__name__)

GENERATED_CONFIG = RUNTIME_DIR / "litellm.yaml"


def _model_info(kwargs: dict) -> dict:
    params = kwargs.get("litellm_params") or {}
    for metadata in (params.get("metadata"), params.get("litellm_metadata")):
        if isinstance(metadata, dict) and metadata.get("model_info"):
            return metadata["model_info"]
    return params.get("model_info") or {}


class UsageHook(CustomLogger):
    def __init__(self, ledger: UsageLedger | None = None) -> None:
        super().__init__()
        self.ledger = ledger or UsageLedger()

    def may_spend(self) -> bool:
        try:
            return self.ledger.within(paid_limits(load_models()))   # read live: the app may change it
        except Exception:  # noqa: BLE001 — if spending can't be checked, don't spend
            log.exception("could not check the spending limit; paid models are off")
            return False

    async def async_pre_call_deployment_hook(self, kwargs, call_type):
        """Free Gemini accounts have no room for stored prompt caches: asking for one fails."""
        if str(kwargs.get("model", "")).startswith("gemini") or kwargs.get("custom_llm_provider") == "gemini":
            return _without_cache_marks(kwargs)
        return None

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        info, entry = _model_info(kwargs), kwargs.get("standard_logging_object") or {}
        if str(info.get("id", "")).count("|") < 2:
            return
        try:
            self.ledger.record(
                info["id"], free=info.get("bot_free") is True, ok=True,
                tokens_in=entry.get("prompt_tokens") or 0, tokens_out=entry.get("completion_tokens") or 0,
                list_usd=kwargs.get("response_cost") or entry.get("response_cost") or 0.0)
        except Exception:  # noqa: BLE001 — bookkeeping must not break replies
            log.exception("could not record usage")


def _without_cache_marks(value):
    if isinstance(value, dict):
        return {k: _without_cache_marks(v) if k in ("messages", "system", "tools", "content", "function") else v
                for k, v in value.items() if k != "cache_control"}
    if isinstance(value, list):
        return [_without_cache_marks(v) for v in value]
    return value


usage_hook = UsageHook()


def write_config(plan, master_key_env: str, path: Path = GENERATED_CONFIG) -> Path:
    text = yaml.safe_dump(litellm_config(plan, master_key_env), sort_keys=False)
    write_private(path, "# Generated from models.yaml at every start; edits are lost.\n" + text)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(prog="discordbot.proxy", description=__doc__)
    parser.add_argument("--port", default="4000")
    args = parser.parse_args()

    cfg = load_config()                              # also loads .env
    if not os.getenv(cfg.kernel.auth_token_env):     # without one LiteLLM would accept anybody
        raise SystemExit(f"[proxy] set {cfg.kernel.auth_token_env} in .env to run the proxy by hand")
    plan = build_plan(load_models(), os.environ)
    for warning in plan.warnings:
        print(f"[proxy][warn] {warning}", file=sys.stderr)
    config = write_config(plan, cfg.kernel.auth_token_env)

    from litellm import run_server
    from litellm.proxy.proxy_server import app
    app.add_middleware(Rotator, deployments=plan.deployments, master_key=os.environ[cfg.kernel.auth_token_env],
                       may_spend=usage_hook.may_spend, ledger=usage_hook.ledger,
                       resting=RestingKeys(usage_hook.ledger.path))
    # 127.0.0.1: this computer only, never the network
    run_server(["--config", str(config), "--host", "127.0.0.1", "--port", args.port])


if __name__ == "__main__":
    main()
