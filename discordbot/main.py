"""Start the bot (from the repo root):

    python -m discordbot              # mode from config/config.yaml (default: cli)
    python -m discordbot --cli        # chat in this terminal
    python -m discordbot --discord    # connect to Discord
    python -m discordbot --admin      # the admin app, in the browser (this computer only)
    python -m discordbot --cli --kernel mock   # offline test, no keys needed

Startup checks run first (keys, runtime, model proxy), then the chosen channel.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from .channels.history import HistoryRegistry
from .chatlog import ChatLog
from .config import load_config
from .kernel import build_kernel
from .limits import UserLimiter
from .orchestrator.core import Orchestrator
from .personas import PersonaStore
from .preflight import run_preflight
from .sandbox import Sandbox, SandboxError
from .sessions import SessionManager
from .skills import SkillStore
from .status import keep_current
from .tools import build_tools

log = logging.getLogger(__name__)


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        stream=sys.stdout,
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("discord").setLevel(logging.WARNING)


def build_app(cfg) -> Orchestrator:
    kernel = build_kernel(cfg)
    sessions = SessionManager(kernel, cfg)
    personas = PersonaStore(cfg.personas_dir)
    history = HistoryRegistry()
    skills = SkillStore(cfg.skills_dir)
    skills.ensure_plugin()
    sandbox = Sandbox(cfg.sandbox) if cfg.sandbox.enabled else None
    kernel.set_tools_factory(lambda conversation_id: build_tools(
        conversation_id, personas=personas, sessions=sessions, history=history, skills=skills,
        sandbox=sandbox))

    log.info("app built: kernel=%s model=%s proxy=%s personas=%s",
             cfg.kernel.adapter, cfg.kernel.model, cfg.kernel.base_url or "direct", personas.list_names())
    orchestrator = Orchestrator(kernel, sessions, personas, cfg, history=history, skills=skills)
    orchestrator.limiter = UserLimiter(cfg.user_limits)
    orchestrator.chats = ChatLog()
    orchestrator.sandbox = sandbox
    return orchestrator


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="discordbot", description="AI chat bot")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cli", action="store_true", help="chat in the terminal")
    mode.add_argument("--discord", action="store_true", help="run the Discord bot")
    mode.add_argument("--admin", action="store_true", help="open the admin app in the browser")
    parser.add_argument("--kernel", choices=["claude_agent_sdk", "mock"],
                        help="override kernel adapter (mock = no keys, no proxy)")
    return parser.parse_args()


async def _prepare_sandbox(sandbox: Sandbox) -> None:
    """Ahead of the first use, while the bot already answers."""
    try:
        await sandbox.prepare()
    except SandboxError as exc:
        log.warning("the bot can't run code for now: %s", exc)


async def _run(cfg, mode: str) -> None:
    runner = await run_preflight(cfg, mode)
    orchestrator = build_app(cfg)
    sessions = orchestrator.sessions
    tasks = [asyncio.create_task(keep_current(
        lambda: {"mode": mode, "conversations": sessions.active_count, **orchestrator.about},
        orchestrator.skills.live, sessions.close_when_idle,
        lambda: sessions.close_when_idle(cfg.kernel.idle_minutes)))]
    if runner is not None:                # the bot started the proxy, so it can apply new keys itself
        orchestrator.model_ready = runner.ready
        tasks.append(asyncio.create_task(runner.watch(lambda: sessions.busy)))
    if orchestrator.sandbox is not None and cfg.kernel.adapter != "mock":
        tasks.append(asyncio.create_task(_prepare_sandbox(orchestrator.sandbox)))
    try:
        if mode == "cli":
            from .channels.terminal import TerminalAdapter
            await TerminalAdapter(orchestrator, cfg).run()
        else:
            from .channels.discord.bot import run_discord
            await run_discord(orchestrator, cfg)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if runner is not None:
            await runner.stop()


def main() -> None:
    args = parse_args()
    cfg = load_config()
    setup_logging(cfg.log_level)
    if args.admin:
        from .admin import run_admin
        run_admin(cfg)
        return
    if args.kernel:
        cfg.kernel.adapter = args.kernel
    if args.kernel == "mock":
        cfg.kernel.base_url = ""          # mock needs no proxy
    mode = "discord" if args.discord else "cli" if args.cli else cfg.run.mode

    try:
        asyncio.run(_run(cfg, mode))
    except KeyboardInterrupt:
        print("\nstopped.")
