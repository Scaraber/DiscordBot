"""Central configuration: config/config.yaml + .env (secrets)."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import dotenv_values

log = logging.getLogger(__name__)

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
    idle_minutes: float = 30
    permission_mode: str = "dontAsk"
    allowed_tools: list[str] = field(default_factory=list)
    disallowed_tools: list[str] = field(
        default_factory=lambda: ["WebFetch", "WebSearch", "Bash", "Write", "Edit", "NotebookEdit", "KillShell"]
    )


@dataclass
class RateLimitConfig:
    user_messages: int = 6
    per_seconds: int = 60


@dataclass
class UserLimitsConfig:
    enabled: bool = True
    messages: int = 30            # per window; a heavy message counts as up to 10
    window_hours: float = 5
    weekly_messages: int = 200


@dataclass
class ReplyConfig:
    max_chars: int = 500
    hard_factor: float = 1.2


@dataclass
class SandboxConfig:
    enabled: bool = True
    timeout_seconds: int = 10
    memory_mb: int = 256
    max_output_chars: int = 4000
    max_parallel: int = 2


@dataclass
class RunConfig:
    mode: str = "cli"
    auto_start_proxy: bool = True


@dataclass
class Config:
    discord: DiscordConfig = field(default_factory=DiscordConfig)
    kernel: KernelConfig = field(default_factory=KernelConfig)
    rate_limit: RateLimitConfig = field(default_factory=RateLimitConfig)
    user_limits: UserLimitsConfig = field(default_factory=UserLimitsConfig)
    reply: ReplyConfig = field(default_factory=ReplyConfig)
    sandbox: SandboxConfig = field(default_factory=SandboxConfig)
    run: RunConfig = field(default_factory=RunConfig)
    default_persona: str = "basic"
    personas_dir: Path = DATA_DIR / "personas"
    skills_dir: Path = DATA_DIR / "skillpack"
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


def env_file() -> Path:
    """The file keys are read from: the private one if it exists."""
    return PRIVATE_ENV_FILE if PRIVATE_ENV_FILE.exists() else REPO_ROOT / ".env"


def read_env_file() -> dict[str, str]:
    return {k: v or "" for k, v in dotenv_values(env_file()).items()}


_loaded: set[str] = set()        # names this module put into the environment


def load_env() -> None:
    """Load the saved keys and the .env file into the environment. Can be called
    again after a change: names that are gone from both are dropped. Variables set
    outside keep their value, except that a saved key always wins."""
    from .keystore import KeyStore, KeyStoreError
    values = read_env_file()
    saved: dict[str, str] = {}
    store = KeyStore()
    if store.exists:
        try:
            saved = store.load()
        except KeyStoreError as exc:
            log.error("saved keys are not available: %s", exc)
    for name in _loaded - values.keys() - saved.keys():
        os.environ.pop(name, None)
    for name, value in {**values, **saved}.items():
        if name in _loaded or name in saved or name not in os.environ:
            os.environ[name] = value
            _loaded.add(name)
    _loaded.intersection_update({**values, **saved})


def load_config(path: Path | None = None) -> Config:
    load_env()
    cfg = Config()
    cfg_path = path or CONFIG_PATH
    if cfg_path.exists():
        raw = _read_yaml_clean(cfg_path)
        _apply(cfg.discord, raw.get("discord"))
        _apply(cfg.kernel, raw.get("kernel"))
        _apply(cfg.rate_limit, raw.get("rate_limit"))
        _apply(cfg.user_limits, raw.get("user_limits"))
        _apply(cfg.reply, raw.get("reply"))
        _apply(cfg.sandbox, raw.get("sandbox"))
        _apply(cfg.run, raw.get("run"))
        for key in ("default_persona", "log_level"):
            if key in raw:
                setattr(cfg, key, raw[key])
    cfg.discord.token = os.getenv("DISCORD_TOKEN", cfg.discord.token)
    return cfg
