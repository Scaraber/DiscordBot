"""Orchestrator: runs one turn.

  envelope -> persona + prompt -> kernel -> actions

The agent loop itself lives in the kernel, not here.
"""
from __future__ import annotations

import asyncio
import logging
import time

from ..channels.envelope import MessageEnvelope
from ..channels.history import HistoryRegistry
from ..chatlog import ChatLog
from ..errors import humanize
from ..kernel.port import KernelPort
from ..limits import UserLimiter, blocked_message
from ..personas import PersonaStore
from ..sandbox import Sandbox
from ..secrets import redact
from ..sessions import SessionManager
from ..settings import Settings
from ..skills import SkillStore
from .actions import Action, SayAction
from .composer import compose
from .prompt import build_system_prompt, build_user_prompt

log = logging.getLogger(__name__)


class Orchestrator:
    def __init__(
        self,
        kernel: KernelPort,
        sessions: SessionManager,
        personas: PersonaStore,
        cfg,
        history: HistoryRegistry | None = None,
        skills: SkillStore | None = None,
    ) -> None:
        self.kernel = kernel
        self.sessions = sessions
        self.personas = personas
        self.cfg = cfg
        self.history = history or HistoryRegistry()      # adapters register fetchers here
        self.skills = skills or SkillStore(cfg.skills_dir)  # adapters expose /skills approve
        self.limiter: UserLimiter | None = None      # per-person allowance; set by main.build_app
        self.sandbox: Sandbox | None = None          # runs code for people; set by main.build_app
        self.about: dict = {}                        # shown in the admin app, e.g. the bot's name
        self.chats: ChatLog | None = None            # history for the admin app; set by main.build_app
        self.model_ready: asyncio.Event | None = None    # cleared while the proxy restarts

    async def handle(self, env: MessageEnvelope) -> list[Action]:
        """Run one turn. Returns typed actions for the adapter to render."""
        started = time.monotonic()
        log.info("turn start   | %s | %s: %r", env.conversation_id, env.user_display, env.content[:80])
        if not self.sessions.rate_limiter.allow(env.user_id):
            log.info("turn blocked | rate limit hit for user %s", env.user_id)
            return [SayAction("You're sending messages a bit fast — give me a minute.")]

        limiter = self.limiter if env.channel != "cli" else None    # the terminal is the owner's
        if limiter and (used_up := limiter.start(env.user_id, env.user_display)):
            log.info("turn blocked | %s allowance used up for user %s", used_up.kind, env.user_id)
            return [SayAction(blocked_message(used_up))]
        if self.model_ready is not None:
            await self.model_ready.wait()

        handle = self.sessions.handle_for(env.conversation_id)
        async with handle.lock:                      # serialize turns per conversation
            settings = self._settings()
            max_chars = settings.max_reply_chars if settings.max_reply_chars is not None else self.cfg.reply.max_chars
            persona = self.personas.get(handle.persona_name or settings.default_persona or self.cfg.default_persona)
            system_prompt = build_system_prompt(
                persona.prompt, env.channel, env.capabilities, max_chars, settings.house_rules
            )
            kernel_session = await self.sessions.kernel_session(handle, system_prompt)
            log.info("session      | persona=%s reused=%s", persona.name,
                     handle.kernel_session is kernel_session)

            prompt = build_user_prompt(env)
            log.info("context      | backlog=%d chain=%d prompt_chars=%d",
                     len(env.recent_messages), len(env.reply_chain), len(prompt))

            async def _heartbeat() -> None:
                while True:
                    await asyncio.sleep(10)
                    log.info("waiting      | kernel still thinking… %.0fs elapsed (%s)",
                             time.monotonic() - started, env.conversation_id)

            chunks: list[str] = []
            error: str | None = None
            result_data: dict = {}
            heartbeat = asyncio.create_task(_heartbeat())
            try:
                async for event in self.kernel.send(kernel_session, prompt):
                    if event.type == "text":
                        chunks.append(event.text)
                        log.info("kernel text  | +%d chars", len(event.text))
                    elif event.type == "tool_use":
                        log.info("kernel tool  | %s", event.data.get("name", "?"))
                    elif event.type == "thinking":
                        log.debug("kernel       | thinking…")
                    elif event.type == "error":
                        error = event.text
                        log.warning("kernel error | %s", (event.text or "")[:200])
                    elif event.type == "done":
                        result_data = event.data
                        if event.data.get("is_error"):
                            error = "kernel reported an error result"
            finally:
                heartbeat.cancel()

            if limiter:
                limiter.finish(env.user_id, result_data.get("usage"), failed=bool(error and not chunks))
            if error and not chunks:
                log.error("turn failed (%s): %s", env.conversation_id, error)
                reply = redact(humanize(error))
                self._keep(env, persona.name, reply, settings.chat_days, ok=False)
                return [SayAction(reply)]

            reply_text = redact("\n".join(c for c in chunks if c).strip())
            self._keep(env, persona.name, reply_text, settings.chat_days, ok=True)
            actions = compose(reply_text, env.capabilities) if reply_text else []
            actions = [self._enforce_length(a, max_chars) for a in actions]

            log.info("turn done    | %.1fs | api_turns=%s | reply_chars=%d actions=%s",
                     time.monotonic() - started, result_data.get("num_turns"),
                     len(reply_text),
                     [type(a).__name__ for a in actions])
            return actions

    @staticmethod
    def _settings() -> Settings:
        """Read for every message, so that changes in the admin app apply at once."""
        try:
            return Settings.load()
        except Exception:  # noqa: BLE001
            log.exception("could not read the settings; using the defaults")
            return Settings()

    def _keep(self, env: MessageEnvelope, persona: str, reply: str, days: int, ok: bool) -> None:
        if self.chats is None:
            return
        try:
            self.chats.add(conversation=env.conversation_id, title=env.conversation_name or env.conversation_id,
                           user_id=env.user_id, user_name=env.user_display, text=redact(env.content),
                           persona=persona, reply=reply, ok=ok, keep_days=days)
        except Exception:  # noqa: BLE001 — the reply matters more than the record
            log.exception("could not save the chat")

    def _enforce_length(self, action: Action, limit: int) -> Action:
        """Hard reply-length cutoff (config reply.max_chars * hard_factor).
        The soft limit lives in the system prompt; this is the backstop."""
        if limit <= 0 or not isinstance(action, SayAction):
            return action
        hard = int(limit * self.cfg.reply.hard_factor)
        text = action.text
        if len(text) <= hard:
            return action
        window = text[:hard]
        cut = max(window.rfind(". "), window.rfind("! "), window.rfind("? "), window.rfind("\n"))
        if cut < hard // 3:
            cut = window.rfind(" ")
        if cut < hard // 3:
            cut = hard
        return SayAction(window[:cut].rstrip() + " […]")
