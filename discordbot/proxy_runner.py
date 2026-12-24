"""Runs the LiteLLM proxy as a child of the bot, and restarts it when keys change."""
from __future__ import annotations

import asyncio
import atexit
import logging
import os
import secrets
import subprocess
import sys
from collections.abc import Callable
from urllib.parse import urlparse

import aiohttp

from . import config, models, settings
from .keystore import KeyStore

log = logging.getLogger(__name__)

STARTUP_SECONDS = 60


class ProxyError(RuntimeError):
    pass


async def proxy_alive(base_url: str) -> bool:
    url = base_url.rstrip("/") + "/health/liveliness"
    try:
        async with aiohttp.ClientSession() as http:
            async with http.get(url, timeout=aiohttp.ClientTimeout(total=2)) as resp:
                return resp.status < 500
    except Exception:  # noqa: BLE001
        return False


def _signature() -> tuple:
    """Changes when the proxy has to be restarted. Spending limits are not part of
    it, because the proxy reads those for every request."""
    raw = models.load_models()
    plan = models.build_plan(raw, os.environ)
    return (tuple((d.id, d.order, d.free, d.max_prompt_tokens, repr(d.params), os.getenv(d.key_name or "", "")) for d in plan.deployments),
            repr(raw.get("litellm_settings")))


def _mtimes() -> tuple:
    result = []
    for path in (config.env_file(), KeyStore().path, models.MODELS_PATH, settings.SETTINGS_PATH):
        try:
            result.append((str(path), path.stat().st_mtime_ns))
        except FileNotFoundError:
            result.append((str(path), 0))
    return tuple(result)


class ProxyRunner:
    def __init__(self, base_url: str, master_key_env: str) -> None:
        self.base_url = base_url
        self.master_key_env = master_key_env
        self.ready = asyncio.Event()                 # cleared while the proxy restarts
        self._proc: subprocess.Popen | None = None
        self._seen = _mtimes()
        self._running = _signature()

    async def start(self) -> None:
        if not os.getenv(self.master_key_env):       # nobody needs to know it: make a new one each start
            os.environ[self.master_key_env] = "sk-" + secrets.token_urlsafe(32)
        port = str(urlparse(self.base_url).port or 4000)
        log.info("starting LiteLLM proxy on port %s ...", port)
        self._proc = subprocess.Popen(  # noqa: ASYNC220 — must outlive this coroutine
            [sys.executable, "-m", "discordbot.proxy", "--port", port],
            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, cwd=config.REPO_ROOT,
        )
        atexit.register(self._proc.terminate)
        for _ in range(STARTUP_SECONDS):
            if self._proc.poll() is not None:
                raise ProxyError("the proxy exited immediately, usually because of an error in models.yaml "
                                 "or a busy port. Run `python -m discordbot.proxy` to see its output.")
            if await proxy_alive(self.base_url):
                log.info("proxy is up")
                self.ready.set()
                return
            await asyncio.sleep(1)
        raise ProxyError(f"the proxy did not start within {STARTUP_SECONDS}s. "
                         "Run `python -m discordbot.proxy` to see its output.")

    async def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        atexit.unregister(proc.terminate)
        proc.terminate()
        try:
            await asyncio.to_thread(proc.wait, 10)
        except subprocess.TimeoutExpired:
            proc.kill()

    async def check(self, is_busy: Callable[[], bool]) -> bool:
        """Restart if the keys changed. Returns True if it did."""
        seen = _mtimes()
        if seen != self._seen:
            self._seen = seen
            config.load_env()                        # also lets replies mask the new keys
        elif self.ready.is_set():
            return False
        wanted = _signature()
        if wanted == self._running and self.ready.is_set():
            return False
        self.ready.clear()                           # new messages wait here...
        while is_busy():  # noqa: ASYNC110         # ...while running ones finish
            await asyncio.sleep(0.5)
        log.info("keys changed: restarting the proxy")
        await self.stop()
        self._running = wanted
        await self.start()
        return True

    async def watch(self, is_busy: Callable[[], bool], interval: float = 3) -> None:
        while True:
            await asyncio.sleep(interval)
            try:
                await self.check(is_busy)
            except Exception as exc:  # noqa: BLE001 — a typo in a file must not stop the bot
                log.error("could not apply the changed keys or settings: %s", exc)
                self.ready.set()                     # let messages through; they get a readable error
