"""CLI channel adapter — chat with the bot in your terminal.

Second channel through the same gateway: builds the same MessageEnvelope,
gets the same typed actions back. capabilities=("text",) so polls/images
degrade to plain text automatically (proof the abstraction works).

Slash commands are parsed from the message stream, same as any channel:
  /personas   /persona <name>   /usage   /health   /quit
"""
from __future__ import annotations

import asyncio
import getpass

from ....orchestrator.actions import SayAction
from ....orchestrator.core import Orchestrator
from ...envelope import ContextMessage, MessageEnvelope

CONVERSATION_ID = "cli:local"
BANNER = """\
─────────────────────────────────────────────
 v4 agent — terminal channel
 /personas · /persona <name> · /skills · /usage · /health · /quit
─────────────────────────────────────────────"""


class CliAdapter:
    def __init__(self, orchestrator: Orchestrator, cfg) -> None:
        self.orchestrator = orchestrator
        self.cfg = cfg
        self.user = getpass.getuser() or "you"
        self.history: list[ContextMessage] = []      # rolling local context

    def _envelope(self, content: str) -> MessageEnvelope:
        return MessageEnvelope(
            channel="cli",
            conversation_id=CONVERSATION_ID,
            user_id="local",
            user_display=self.user,
            content=content,
            recent_messages=self.history[-self.cfg.discord.context_depth:],
            capabilities=("text",),
        )

    def _remember(self, author: str, author_id: str, content: str, is_bot: bool) -> None:
        self.history.append(ContextMessage(author, author_id, content, is_bot))
        self.history = self.history[-50:]

    async def _command(self, line: str) -> bool:
        """Returns True if the line was a command."""
        cmd, _, arg = line.partition(" ")
        personas = self.orchestrator.personas
        if cmd == "/quit":
            raise EOFError
        if cmd == "/personas":
            print("available:", ", ".join(personas.list_names()) or "(none)")
            return True
        if cmd == "/persona":
            if arg.strip() in personas.list_names():
                self.orchestrator.sessions.set_persona(CONVERSATION_ID, arg.strip())
                print(f"persona -> {arg.strip()} (applies to the next reply)")
            else:
                print(f"unknown persona '{arg.strip()}' — try /personas")
            return True
        if cmd == "/skills":
            store = getattr(self.orchestrator, "skill_store", None)
            if store is None:
                print("skills not enabled")
                return True
            sub, _, sname = arg.partition(" ")
            sname = sname.strip()
            if sub == "approve" and sname:
                if store.approve(sname):
                    await self.orchestrator.sessions.close_all()
                    print(f"approved {sname} — live on next message")
                else:
                    print(f"no pending skill '{sname}'")
            elif sub == "reject" and sname:
                print(f"rejected {sname}" if store.reject(sname) else f"no pending skill '{sname}'")
            else:
                print(f"live: {', '.join(store.list_live()) or '(none)'}")
                print(f"pending: {', '.join(store.list_pending()) or '(none)'}")
                print("approve with: /skills approve <name>")
            return True
        if cmd == "/usage":
            from ....models import load_models, paid_limits
            from ....usage import UsageLedger, report
            print(report(UsageLedger(), paid_limits(load_models())))
            return True
        if cmd == "/health":
            print(
                f"kernel={self.cfg.kernel.adapter} model={self.cfg.kernel.model} "
                f"proxy={self.cfg.kernel.base_url or 'direct'} "
                f"sessions={self.orchestrator.sessions.active_count}"
            )
            return True
        return False

    async def run(self) -> None:
        registry = getattr(self.orchestrator, "history_registry", None)
        if registry is not None:
            async def _fetch(limit: int):
                return self.history[-limit:]
            registry.register(CONVERSATION_ID, _fetch)
        print(BANNER)
        while True:
            try:
                line = (await asyncio.to_thread(input, f"{self.user}> ")).strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not line:
                continue
            try:
                if await self._command(line):
                    continue
            except EOFError:
                break

            self._remember(self.user, "local", line, is_bot=False)
            actions = await self.orchestrator.handle(self._envelope(line))
            for action in actions:
                if isinstance(action, SayAction):
                    print(f"\nbot> {action.text}\n")
                    self._remember("bot", "bot", action.text, is_bot=True)
        print("bye.")
        await self.orchestrator.sessions.shutdown()
