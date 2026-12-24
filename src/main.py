"""One-command entrypoint (run from the repo root):

    python -m src.main              # mode from config/config.yaml (default: cli)
    python -m src.main --cli        # chat in this terminal
    python -m src.main --discord    # connect to Discord
    python -m src.main --admin      # manage keys and limits in the browser (this computer only)
    python -m src.main --cli --kernel mock   # offline smoke test, no keys needed

Startup: preflight (env keys, kernel CLI, proxy — auto-started if configured)
-> build layers -> run the chosen channel adapter.
"""
from __future__ import annotations

import argparse
import asyncio
import logging

from .bus import EventBus
from .config import load_config
from .kernel import build_kernel
from .limits import UserLimiter
from .orchestrator.core import Orchestrator
from .preflight import run_preflight
from .services.memory import build_memory
from .services.personas import PersonaStore
from .sessions import SessionManager
from .telemetry import setup_logging

log = logging.getLogger(__name__)


def build_app(cfg):
    bus = EventBus()
    kernel = build_kernel(cfg)
    sessions = SessionManager(kernel, cfg)
    personas = PersonaStore(cfg.personas_dir)
    memory = build_memory(cfg)

    from .gateway.history import HistoryRegistry
    from .services.skills import SkillStore
    history_registry = HistoryRegistry()
    skill_store = SkillStore(cfg.skills_dir)
    skill_store.ensure_plugin()

    if hasattr(kernel, "set_tools_factory"):        # agent's self-service tools
        from .services.context_tools import build_context_tools
        from .services.personas.tools import build_persona_tools
        from .services.skills.tools import build_skill_tools, build_web_tools
        kernel.set_tools_factory(
            lambda conversation_id: (
                build_persona_tools(personas, sessions, conversation_id)
                + build_context_tools(history_registry, conversation_id)
                + build_web_tools()
                + build_skill_tools(skill_store)
            )
        )

    orchestrator = Orchestrator(kernel, sessions, personas, memory, bus, cfg)
    orchestrator.limiter = UserLimiter(cfg.user_limits)
    orchestrator.history_registry = history_registry   # adapters register fetchers here
    orchestrator.skill_store = skill_store             # adapters expose /skills approve

    # Background wiring (services subscribe here as they land):
    # bus.subscribe(Topics.TURN_COMPLETED, memory_extraction_handler)   # mem0, later
    # bus.subscribe(Topics.IMAGE_REQUESTED, imagegen_queue_handler)     # imagegen, later

    log.info(
        "v4 app built: kernel=%s model=%s proxy=%s personas=%s",
        cfg.kernel.adapter, cfg.kernel.model, cfg.kernel.base_url or "direct",
        personas.list_names(),
    )
    return orchestrator, bus, cfg


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="src", description="v4 agent bot")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cli", action="store_true", help="chat in the terminal")
    mode.add_argument("--discord", action="store_true", help="run the Discord bot")
    mode.add_argument("--admin", action="store_true", help="manage keys and limits in the browser")
    parser.add_argument("--kernel", choices=["claude_agent_sdk", "mock", "opencode"],
                        help="override kernel adapter (mock = no keys, no proxy)")
    return parser.parse_args()


async def _run(cfg, mode: str) -> None:
    runner = await run_preflight(cfg, mode)
    orchestrator, bus, cfg = build_app(cfg)
    watcher = None
    if runner is not None:                # the bot owns the proxy, so it can apply new keys itself
        orchestrator.model_ready = runner.ready
        watcher = asyncio.create_task(runner.watch(lambda: orchestrator.sessions.busy))
    try:
        if mode == "cli":
            from .gateway.adapters.cli.repl import CliAdapter
            await CliAdapter(orchestrator, cfg).run()
        else:
            from .gateway.adapters.discord.bot import run_discord
            await run_discord(orchestrator, bus, cfg)
    finally:
        if watcher is not None:
            watcher.cancel()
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


if __name__ == "__main__":
    main()
