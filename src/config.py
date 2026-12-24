"""Central configuration: config/config.yaml + .env (secrets)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config" / "config.yaml"
DATA_DIR = Path(os.getenv("DISCORDBOT_DATA_DIR") or REPO_ROOT / "data")   # the server keeps data outside the code
PRIVATE_ENV_FILE = Path.home() / ".discord-bot" / ".env"   # keys kept away from the bot's folder


@dataclass
class DiscordConfig:
    token: str = ""
    respond_on_mention: bool = True
    respond_on_reply: bool = True
    respond_in_dm: bool = True
    context_depth: int = 15
    context_max_age_minutes: int = 90
    reply_chain_depth: int = 30
    include_bot_messages: bool = False


@dataclass
class KernelConfig:
    adapter: str = "claude_agent_sdk"
    model: str = "chat-default"
    base_url: str = "http://127.0.0.1:4000"
    auth_token_env: str = "LITELLM_MASTER_KEY"
    cli_path: str = ""
    max_turns: int = 12
    permission_mode: str = "dontAsk"
    allowed_tools: list[str] = field(default_factory=list)
    disallowed_tools: list[str] = field(
        default_factory=lambda: ["WebFetch", "WebSearch", "Bash", "Write", "Edit", "NotebookEdit", "KillShell"]
    )
    idle_session_minutes: int = 60


@dataclass
class RateLimitConfig:
    user_messages: int = 6
    per_seconds: int = 60


@dataclass
class ReplyConfig:
    max_chars: int = 500
    hard_factor: float = 1.2


@dataclass
class RunConfig:
    mode: str = "cli"
    auto_start_proxy: bool = True


@dataclass
class Config:
    discord: DiscordConfig = field(default_factory=DiscordConfig)
    kernel: KernelConfig = field(default_factory=KernelConfig)
    rate_limit: RateLimitConfig = field(default_factory=RateLimitConfig)
    reply: ReplyConfig = field(default_factory=ReplyConfig)
    run: RunConfig = field(default_factory=RunConfig)
    default_persona: str = "basic"
    personas_dir: Path = DATA_DIR / "personas"
    skills_dir: Path = DATA_DIR / "skillpack"
    memory_provider: str = "null"
    log_level: str = "INFO"


def _apply(section_obj, data: dict) -> None:
    for key, value in (data or {}).items():
        if hasattr(section_obj, key):
            setattr(section_obj, key, value)


def _read_yaml_clean(cfg_path: Path) -> dict:
    """Read YAML defensively. Cloud-sync (Google Drive) can overwrite a file
    with shorter content WITHOUT truncating, leaving a tail of NUL bytes that
    makes yaml choke ('unacceptable character #x0000'). Strip NULs and other
    stray control chars so a re-synced config still loads."""
    data = cfg_path.read_bytes()
    if b"\x00" in data:
        data = data.replace(b"\x00", b"")
    text = data.decode("utf-8", errors="replace")
    text = "".join(ch for ch in text if ch in "\t\n\r" or ord(ch) >= 0x20)
    return yaml.safe_load(text) or {}


def load_config(path: Path | None = None) -> Config:
    load_dotenv(PRIVATE_ENV_FILE if PRIVATE_ENV_FILE.exists() else REPO_ROOT / ".env")
    cfg = Config()
    cfg_path = path or CONFIG_PATH
    if cfg_path.exists():
        raw = _read_yaml_clean(cfg_path)
        _apply(cfg.discord, raw.get("discord"))
        _apply(cfg.kernel, raw.get("kernel"))
        _apply(cfg.rate_limit, raw.get("rate_limit"))
        _apply(cfg.reply, raw.get("reply"))
        _apply(cfg.run, raw.get("run"))
        for key in ("default_persona", "memory_provider", "log_level"):
            if key in raw:
                setattr(cfg, key, raw[key])
    cfg.discord.token = os.getenv("DISCORD_TOKEN", cfg.discord.token)
    return cfg
