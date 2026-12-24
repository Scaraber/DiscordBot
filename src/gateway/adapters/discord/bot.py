"""Discord adapter (§2): platform events -> envelope -> orchestrator -> render.

Triggers (each toggleable in config.yaml): @mention, reply to the bot, DM.
Slash commands: /persona, /skills, /usage, /health.
Required intents in the developer portal: message content, server members.
"""
from __future__ import annotations

import logging
from typing import Literal

import discord
from discord import app_commands

from ....bus import EventBus, Topics
from ....limits import status_message
from ....orchestrator.core import Orchestrator
from . import context as ctx
from .renderer import render

log = logging.getLogger(__name__)


def _is_admin(interaction: discord.Interaction) -> bool:
    return interaction.guild is not None and interaction.permissions.administrator


class DiscordAdapter(discord.Client):
    def __init__(self, orchestrator: Orchestrator, bus: EventBus, cfg) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        super().__init__(intents=intents)
        self.orchestrator = orchestrator
        self.bus = bus
        self.cfg = cfg
        self.tree = app_commands.CommandTree(self)
        self._register_commands()

    # ---------------------------------------------------------------- events
    async def setup_hook(self) -> None:
        await self.tree.sync()

    async def on_ready(self) -> None:
        log.info("discord ready as %s (%d guilds)", self.user, len(self.guilds))

    async def on_message(self, message: discord.Message) -> None:
        if message.author == self.user or message.author.bot:
            return
        if not await self._is_triggered(message):
            return

        envelope = await ctx.build_envelope(message, self.cfg)
        registry = getattr(self.orchestrator, "history_registry", None)
        if registry is not None:
            registry.register(envelope.conversation_id, ctx.make_history_fetcher(message.channel))
        self.bus.publish(Topics.MESSAGE_RECEIVED, envelope)

        log.info("discord in   | #%s | %s: %r", getattr(message.channel, "name", "dm"),
                 message.author.display_name, (message.clean_content or "")[:80])
        async with message.channel.typing():
            actions = await self.orchestrator.handle(envelope)
        if actions:
            log.info("discord out  | rendering %d action(s)", len(actions))
            await render(actions, message)
        else:
            log.info("discord out  | nothing to send")

    async def _is_triggered(self, message: discord.Message) -> bool:
        d = self.cfg.discord
        if message.guild is None:
            return d.respond_in_dm
        if d.respond_on_mention and self.user in message.mentions:
            return True
        if d.respond_on_reply and message.reference is not None:
            ref = message.reference.resolved
            if isinstance(ref, discord.Message) and ref.author == self.user:
                return True
        return False

    # ---------------------------------------------------------- slash commands
    def _register_commands(self) -> None:
        personas = self.orchestrator.personas
        sessions = self.orchestrator.sessions

        @self.tree.command(name="persona", description="List or switch the active personality")
        @app_commands.describe(name="Persona to switch to (leave empty to list)")
        async def persona(interaction: discord.Interaction, name: str = "") -> None:
            if not name:
                names = personas.list_names() or ["(none installed)"]
                await interaction.response.send_message(
                    "Available personas: " + ", ".join(names), ephemeral=True
                )
                return
            if name not in personas.list_names():
                await interaction.response.send_message(f"No persona named '{name}'.", ephemeral=True)
                return
            conversation = (
                f"discord:dm:{interaction.user.id}"
                if interaction.guild is None
                else f"discord:{interaction.guild.id}:{interaction.channel.id}"
            )
            sessions.set_persona(conversation, name)
            await interaction.response.send_message(f"Persona switched to **{name}** (hot-swap on next reply).")

        @persona.autocomplete("name")
        async def persona_names(_: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
            matches = [n for n in personas.list_names() if current.lower() in n.lower()]
            return [app_commands.Choice(name=n, value=n) for n in matches[:25]]   # Discord's maximum

        @self.tree.command(name="skills", description="List / approve / reject bot skills")
        @app_commands.describe(action="what to do", name="skill name (for approve/reject)")
        async def skills(
            interaction: discord.Interaction,
            action: Literal["list", "approve", "reject"] = "list",
            name: str = "",
        ) -> None:
            store = getattr(self.orchestrator, "skill_store", None)
            if store is None:
                await interaction.response.send_message("Skills aren't enabled.", ephemeral=True)
                return
            if action != "list" and not _is_admin(interaction):
                await interaction.response.send_message(
                    "Only server admins can approve or reject skills (run this in the server, not in a DM).",
                    ephemeral=True)
                return
            if action == "approve" and name:
                await interaction.response.defer()      # closing sessions can outlast the 3s reply window
                ok = store.approve(name)
                if ok:
                    await self.orchestrator.sessions.close_all()   # new sessions pick it up
                await interaction.followup.send(
                    f"Approved **{name}** — live now." if ok else f"No pending skill '{name}'.")
                return
            if action == "reject" and name:
                ok = store.reject(name)
                await interaction.response.send_message(
                    f"Rejected **{name}**." if ok else f"No pending skill '{name}'.", ephemeral=True)
                return
            await interaction.response.send_message(
                f"live: {', '.join(store.list_live()) or '(none)'}\n"
                f"pending: {', '.join(store.list_pending()) or '(none)'}\n"
                f"approve with: /skills approve <name>", ephemeral=True)

        @self.tree.command(name="usage", description="How many messages you have left")
        async def usage(interaction: discord.Interaction) -> None:
            limiter = self.orchestrator.limiter
            text = (status_message(limiter.config(), limiter.status(str(interaction.user.id)))
                    if limiter else "There are no message limits right now.")
            await interaction.response.send_message(text, ephemeral=True)

        @self.tree.command(name="health", description="Bot status")
        async def health(interaction: discord.Interaction) -> None:
            await interaction.response.send_message(
                f"kernel: {self.cfg.kernel.adapter} · model: {self.cfg.kernel.model} · "
                f"active sessions: {sessions.active_count}",
                ephemeral=True,
            )

    # -------------------------------------------------------------- lifecycle
    async def close(self) -> None:
        await self.orchestrator.sessions.shutdown()
        await super().close()


async def run_discord(orchestrator: Orchestrator, bus: EventBus, cfg) -> None:
    if not cfg.discord.token:
        raise SystemExit("DISCORD_TOKEN missing — set it in .env")
    try:
        async with DiscordAdapter(orchestrator, bus, cfg) as client:
            await client.start(cfg.discord.token)
    except discord.PrivilegedIntentsRequired:
        raise SystemExit(
            "\n[discord] The bot needs two privileged intents that aren't enabled yet.\n"
            "  Fix: https://discord.com/developers/applications -> your app -> Bot ->\n"
            "  Privileged Gateway Intents -> enable 'Message Content Intent' and\n"
            "  'Server Members Intent' -> Save -> run again.\n"
            "  (Message content = reading chat for context; Members = resolving names.)"
        ) from None
    except discord.LoginFailure:
        raise SystemExit(
            "\n[discord] Login failed — DISCORD_TOKEN in .env is invalid or was reset.\n"
            "  Fix: developer portal -> your app -> Bot -> Reset Token, paste the new one into .env."
        ) from None
