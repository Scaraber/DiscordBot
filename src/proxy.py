"""Starts the LiteLLM proxy with the keys found in .env:  python -m src.proxy

The bot starts this by itself; run it by hand to see the proxy's output.
Also holds the hook the proxy calls to record usage and keep the paid limit.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

import yaml
from litellm.integrations.custom_logger import CustomLogger

from .config import load_config
from .models import build_plan, litellm_config, load_models, paid_limits
from .rotation import RestingKeys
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


def _prompt_tokens(messages, request: dict | None) -> int:
    """A quick estimate, slightly high. Counting exactly would take longer than a failed try."""
    parts = [messages, *((request or {}).get(name) for name in ("system", "tools"))]
    return sum(len(json.dumps(p, default=str, ensure_ascii=False)) for p in parts if p) // 4


class UsageHook(CustomLogger):
    def __init__(self, ledger: UsageLedger | None = None) -> None:
        super().__init__()
        self.ledger = ledger or UsageLedger()
        self.resting = RestingKeys(self.ledger.path)

    async def async_filter_deployments(self, model, healthy_deployments, messages,
                                       request_kwargs=None, parent_otel_span=None):
        """Leave out what can't or mustn't answer now: keys that rest, models the chat is
        too long for, and paid models once a spending limit is reached."""
        infos = [d.get("model_info") or {} for d in healthy_deployments]
        try:
            resting = self.resting.now()
        except Exception:  # noqa: BLE001 — then just try them all
            log.exception("could not read which keys rest")
            resting = {}
        tokens = _prompt_tokens(messages, request_kwargs) if any(i.get("bot_max_prompt") for i in infos) else 0
        paid_allowed = None
        result = []
        for deployment, info in zip(healthy_deployments, infos, strict=True):
            if resting and self.resting.state(str(info.get("id", "||")), resting):
                continue
            if info.get("bot_max_prompt") and tokens > info["bot_max_prompt"]:
                continue
            if info.get("bot_free") is not True:
                if paid_allowed is None:
                    paid_allowed = self._may_spend()
                if not paid_allowed:
                    continue
            result.append(deployment)
        return result

    def _may_spend(self) -> bool:
        try:
            return self.ledger.within(paid_limits(load_models()))   # read live: the page may change it
        except Exception:  # noqa: BLE001 — if spending can't be checked, don't spend
            log.exception("could not check the spending limit; paid models are off")
            return False

    async def async_pre_call_deployment_hook(self, kwargs, call_type):
        """Free Gemini accounts have no room for stored prompt caches: asking for one fails."""
        if str(kwargs.get("model", "")).startswith("gemini") or kwargs.get("custom_llm_provider") == "gemini":
            return _without_cache_marks(kwargs)
        return None

    def _record(self, kwargs: dict, ok: bool) -> None:
        info = _model_info(kwargs)
        if str(info.get("id", "")).count("|") < 2:
            return                                   # failed before a model was picked
        if not ok and "No deployments available" in str(kwargs.get("exception")):
            return                                   # the router gave up; this key's own failure is already noted
        entry = kwargs.get("standard_logging_object") or {}
        try:
            self.ledger.record(
                info["id"], free=info.get("bot_free") is True, ok=ok,
                tokens_in=entry.get("prompt_tokens") or 0,
                tokens_out=entry.get("completion_tokens") or 0,
                list_usd=(kwargs.get("response_cost") or entry.get("response_cost") or 0.0) if ok else 0.0,
            )
        except Exception:  # noqa: BLE001 — bookkeeping must not break replies
            log.exception("could not record usage")
            return
        try:
            if ok:
                self.resting.worked(info["id"])
            else:
                error = kwargs.get("exception")
                status = getattr(error, "status_code", None)
                self.resting.failed(info["id"], int(status) if str(status).isdigit() else None, str(error or ""))
        except Exception:  # noqa: BLE001
            log.exception("could not record a failed key")

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        self._record(kwargs, ok=True)

    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
        self._record(kwargs, ok=False)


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
    parser = argparse.ArgumentParser(prog="src.proxy", description=__doc__)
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
    # 127.0.0.1: this computer only, never the network
    run_server(["--config", str(config), "--host", "127.0.0.1", "--port", args.port])


if __name__ == "__main__":
    main()
