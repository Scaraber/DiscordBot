"""Orchestrator (§5) — deliberately thin. Coordinates one turn:

  envelope -> persona + memory -> kernel -> actions

If this file grows an agent loop, the architecture has failed. ~100 lines.
"""
from __future__ import annotations

import asyncio
import logging
import time

from ..bus import EventBus, Topics
from ..gateway.envelope import MessageEnvelope
from ..kernel.port import KernelPort
from ..limits import UserLimiter, blocked_message
from ..secrets import redact
from ..services.memory.provider import MemoryProvider
from ..services.personas.store import PersonaStore
from ..sessions.manager import SessionManager
from .actions import Action, SayAction
from .context_builder import build_system_prompt, build_user_prompt
from .response_composer import compose

log = logging.getLogger(__name__)


class Orchestrator:
    def __init__(
        self,
        kernel: KernelPort,
        sessions: SessionManager,
        personas: PersonaStore,
        memory: MemoryProvider,
        bus: EventBus,
        cfg,
    ) -> None:
        self.kernel = kernel
        self.sessions = sessions
        self.personas = personas
        self.memory = memory
        self.bus = bus
        self.cfg = cfg
        self.limiter: UserLimiter | None = None      # per-person allowance; set by main.build_app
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
            persona = self.personas.get(handle.persona_name or self.cfg.default_persona)
            system_prompt = build_system_prompt(
                persona.prompt, env.channel, env.capabilities, self.cfg.reply.max_chars
            )
            kernel_session = await self.sessions.kernel_session(handle, system_prompt)
            log.info("session      | persona=%s reused=%s", persona.name,
                     handle.kernel_session is kernel_session)

            participant_ids = {env.user_id} | {m.author_id for m in env.reply_chain}
            memory_notes = await self.memory.notes_for(list(participant_ids), query=env.content)

            prompt = build_user_prompt(env, memory_notes)
            log.info("context      | backlog=%d chain=%d memory=%d prompt_chars=%d",
                     len(env.recent_messages), len(env.reply_chain), len(memory_notes), len(prompt))
            handle.current_task = asyncio.current_task()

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
                from ..errors import humanize
                return [SayAction(redact(humanize(error)))]

            reply_text = redact("\n".join(c for c in chunks if c).strip())
            actions = compose(reply_text, env.capabilities) if reply_text else []
            actions = [self._enforce_length(a) for a in actions]

            self.bus.publish(
                Topics.TURN_COMPLETED,
                {"envelope": env, "reply": reply_text, "result": result_data},
            )
            log.info("turn done    | %.1fs | api_turns=%s | reply_chars=%d actions=%s",
                     time.monotonic() - started, result_data.get("num_turns"),
                     len(reply_text),
                     [type(a).__name__ for a in actions])
            return actions

    def _enforce_length(self, action: Action) -> Action:
        """Hard reply-length cutoff (config reply.max_chars * hard_factor).
        The soft limit lives in the system prompt; this is the backstop."""
        limit = self.cfg.reply.max_chars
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
