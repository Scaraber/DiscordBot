"""Startup preflight: catch dead configs before the first message, with fixes.

Also owns proxy auto-start (run.auto_start_proxy) so `python -m discordbot --cli`
is genuinely one command.
"""
from __future__ import annotations

import importlib.util
import logging
import os
import shutil
import sys
from pathlib import Path

from .models import ModelsConfigError, build_plan, load_models
from .proxy_runner import ProxyError, ProxyRunner, proxy_alive

log = logging.getLogger(__name__)

class PreflightError(SystemExit):
    def __init__(self, message: str) -> None:
        super().__init__(f"\n[preflight] {message}")


# ------------------------------------------------------------------ checks
def check_models() -> list[str]:
    """Is there a model that can answer? Returns warnings; raises when nothing can."""
    try:
        plan = build_plan(load_models(), os.environ)
    except ModelsConfigError as exc:
        raise PreflightError(f"config/models.yaml: {exc}") from None
    if not plan.usable:
        reason = "\n  ".join(plan.warnings) or "no AI key is set"
        raise PreflightError(
            f"no AI model can be used: {reason}\n"
            "  Fix: add a key with  run --admin  (a free Gemini key: https://aistudio.google.com/apikey)"
        )
    log.info("models, in order: %s", plan.summary())
    return plan.warnings


def check_kernel_cli(kernel_cfg) -> None:
    if kernel_cfg.adapter != "claude_agent_sdk":
        return
    if kernel_cfg.cli_path and Path(kernel_cfg.cli_path).exists():
        return
    if _bundled_cli().exists() or shutil.which("claude"):
        return
    raise PreflightError(
        "the kernel runtime (Claude Code) was not found. It normally ships inside the claude-agent-sdk package.\n"
        "  Fix: uv sync --reinstall-package claude-agent-sdk\n"
        "  (or: pip install --force-reinstall claude-agent-sdk; or set kernel.cli_path in config/config.yaml;\n"
        "  or use kernel.adapter: mock to test without it)"
    )


def _bundled_cli() -> Path:
    """Where the SDK wheel keeps its own runtime (found without importing the SDK)."""
    spec = importlib.util.find_spec("claude_agent_sdk")
    package = Path(spec.origin).parent if spec and spec.origin else Path()
    return package / "_bundled" / ("claude.exe" if os.name == "nt" else "claude")


def check_discord_token(cfg) -> None:
    if not cfg.discord.token:
        raise PreflightError("DISCORD_TOKEN is not set in .env (needed for discord mode; try --cli meanwhile)")


# ------------------------------------------------------------ proxy handling
async def ensure_proxy(cfg) -> ProxyRunner | None:
    """Returns the runner if the bot started the proxy itself."""
    base_url = cfg.kernel.base_url
    if not base_url:
        return None                               # direct-to-provider mode
    if await proxy_alive(base_url):
        log.info("proxy already running at %s (restart it yourself after changing keys)", base_url)
        if not os.getenv(cfg.kernel.auth_token_env):
            raise PreflightError(f"a proxy is already running, but {cfg.kernel.auth_token_env} is not set in .env. "
                                 "Stop that proxy, or set the same value for both.")
        return None
    if not cfg.run.auto_start_proxy:
        raise PreflightError(
            f"LiteLLM proxy is not reachable at {base_url}.\n"
            "  Fix: set run.auto_start_proxy: true, or start it: litellm --config config/models.yaml --host 127.0.0.1"
        )
    if importlib.util.find_spec("litellm") is None:
        raise PreflightError("litellm is not installed.\n  Fix: uv sync   (or: pip install -r requirements.txt)")
    runner = ProxyRunner(base_url, cfg.kernel.auth_token_env)
    try:
        await runner.start()
    except ProxyError as exc:
        raise PreflightError(str(exc)) from None
    return runner


# ---------------------------------------------------------------- entrypoint
async def run_preflight(cfg, mode: str) -> ProxyRunner | None:
    warnings: list[str] = []
    if cfg.kernel.base_url:                       # models.yaml only matters when the proxy is used
        warnings = check_models()
    check_kernel_cli(cfg.kernel)
    if mode == "discord":
        check_discord_token(cfg)
    for warning in warnings:
        print(f"[preflight][warn] {warning}", file=sys.stderr)
    return await ensure_proxy(cfg)
