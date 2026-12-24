"""Starts the LiteLLM proxy with the keys found in .env:  python -m src.proxy

The bot starts this by itself; run it by hand to see the proxy's output.
Also holds the hook the proxy calls to record usage and keep the paid limit.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import yaml
from litellm.integrations.custom_logger import CustomLogger

from .config import load_config
from .models import build_plan, litellm_config, load_models, paid_limits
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

    async def async_filter_deployments(self, model, healthy_deployments, messages,
                                       request_kwargs=None, parent_otel_span=None):
        """Leave out paid models once a spending limit is reached."""
        free = [d for d in healthy_deployments if (d.get("model_info") or {}).get("bot_free") is True]
        if len(free) == len(healthy_deployments):
            return healthy_deployments
        try:
            within = self.ledger.within(paid_limits(load_models()))   # read live: the page may change it
        except Exception:  # noqa: BLE001 — if spending can't be checked, don't spend
            log.exception("could not check the spending limit; paid models are off")
            within = False
        return healthy_deployments if within else free

    def _record(self, kwargs: dict, ok: bool) -> None:
        info = _model_info(kwargs)
        if str(info.get("id", "")).count("|") < 2:
            return                                   # failed before a model was picked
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

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        self._record(kwargs, ok=True)

    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
        self._record(kwargs, ok=False)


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
