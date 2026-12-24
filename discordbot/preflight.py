"""Startup preflight: catch dead configs before the first message, with fixes.

Also owns proxy auto-start (run.auto_start_proxy) so `python -m discordbot --cli`
is genuinely one command.
"""
from __future__ import annotations

import asyncio
import atexit
import importlib.util
import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import aiohttp

from .config import REPO_ROOT

log = logging.getLogger(__name__)

_ENV_REF = re.compile(r"os\.environ/([A-Z0-9_]+)")


class PreflightError(SystemExit):
    def __init__(self, message: str) -> None:
        super().__init__(f"\n[preflight] {message}")


# ------------------------------------------------------------------ checks
def check_env_keys(models_yaml: Path, kernel_cfg) -> list[str]:
    """Every os.environ/X referenced by models.yaml must exist in the env.
    Returns warnings for missing optional ones; raises on fatal ones."""
    warnings: list[str] = []
    if not models_yaml.exists():
        raise PreflightError(f"missing {models_yaml} — the proxy has no model config")
    text = models_yaml.read_text(encoding="utf-8")
    active = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    missing = [name for name in sorted(set(_ENV_REF.findall(active))) if not os.getenv(name)]
    if kernel_cfg.base_url and os.getenv(kernel_cfg.auth_token_env) is None:
        missing.append(kernel_cfg.auth_token_env)
    for name in missing:
        if name == kernel_cfg.auth_token_env:
            raise PreflightError(
                f"{name} is not set in .env — invent one (any random string, e.g. sk-mybot-1234). "
                "It's the admin password for your own LiteLLM proxy, not something you obtain."
            )
        warnings.append(f"env var {name} is referenced in models.yaml but not set — that deployment will fail")
    return warnings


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
async def proxy_alive(base_url: str) -> bool:
    url = base_url.rstrip("/") + "/health/liveliness"
    try:
        async with aiohttp.ClientSession() as http:
            async with http.get(url, timeout=aiohttp.ClientTimeout(total=2)) as resp:
                return resp.status < 500
    except Exception:  # noqa: BLE001
        return False


async def ensure_proxy(cfg) -> None:
    base_url = cfg.kernel.base_url
    if not base_url:
        return                                    # direct-to-provider mode
    if await proxy_alive(base_url):
        log.info("proxy already running at %s", base_url)
        return
    if not cfg.run.auto_start_proxy:
        raise PreflightError(
            f"LiteLLM proxy is not reachable at {base_url}.\n"
            "  Fix: set run.auto_start_proxy: true, or start it: litellm --config config/models.yaml --host 127.0.0.1"
        )

    # look next to this interpreter first, so an unactivated venv works too
    search_path = os.pathsep.join([str(Path(sys.executable).parent), os.environ.get("PATH", "")])
    litellm_bin = shutil.which("litellm", path=search_path)
    if not litellm_bin:
        raise PreflightError(
            "auto_start_proxy is on, but the 'litellm' command is missing.\n"
            "  Fix: uv sync   (or: pip install -r requirements.txt)"
        )
    port = str(urlparse(base_url).port or 4000)
    log.info("starting LiteLLM proxy on port %s ...", port)
    proc = subprocess.Popen(  # noqa: ASYNC220 — startup only, must outlive this coroutine
        [litellm_bin, "--config", str(REPO_ROOT / "config" / "models.yaml"), "--host", "127.0.0.1", "--port", port],   # this computer only, never the network
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        cwd=REPO_ROOT,
    )
    atexit.register(proc.terminate)

    for _ in range(45):
        if proc.poll() is not None:
            raise PreflightError(
                "the proxy exited immediately — usually a models.yaml error or a busy port. "
                "See its output with: litellm --config config/models.yaml --host 127.0.0.1"
            )
        if await proxy_alive(base_url):
            log.info("proxy is up")
            return
        await asyncio.sleep(1)
    raise PreflightError("proxy did not become healthy within 45s — to debug, run: litellm --config config/models.yaml --host 127.0.0.1")


# ---------------------------------------------------------------- entrypoint
async def run_preflight(cfg, mode: str) -> None:
    from .config import REPO_ROOT as root
    warnings: list[str] = []
    if cfg.kernel.base_url:                       # models.yaml only matters when the proxy is used
        warnings = check_env_keys(root / "config" / "models.yaml", cfg.kernel)
    check_kernel_cli(cfg.kernel)
    if mode == "discord":
        check_discord_token(cfg)
    for warning in warnings:
        print(f"[preflight][warn] {warning}", file=sys.stderr)
    await ensure_proxy(cfg)
