"""Turns config/models.yaml plus the keys found in .env into a LiteLLM config.

Decides the order: free first, then paid from cheapest to dearest. rotator.py
walks through it for each request.
"""
from __future__ import annotations

import importlib.util
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .config import REPO_ROOT, _read_yaml_clean
from .keystore import KeyStore
from .settings import Settings

MODELS_PATH = REPO_ROOT / "config" / "models.yaml"
MODEL_NAME = "chat-default"
KNOWN_FIELDS = {"title", "key", "link", "free", "models", "params", "max_prompt_tokens"}


class ModelsConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Deployment:
    provider: str
    model: str
    key_name: str                 # name of the environment variable, never its value
    free: bool
    order: int
    params: dict = field(default_factory=dict)
    max_prompt_tokens: int = 0    # 0 = no limit worth checking

    @property
    def route(self) -> str:
        """The name LiteLLM knows it by."""
        return f"{MODEL_NAME}/{self.id}"

    @property
    def id(self) -> str:
        return "|".join((self.provider, self.model, self.key_name))

    def to_litellm(self) -> dict:
        params = {"max_retries": 0, **self.params, "model": self.model}
        if self.key_name:
            params["api_key"] = f"os.environ/{self.key_name}"
        return {
            "model_name": self.route,
            "litellm_params": params,
            "model_info": {"id": self.id, "bot_free": self.free},
        }


@dataclass(frozen=True)
class PaidLimits:
    daily_usd: float = 0.0
    monthly_usd: float = 0.0

    @property
    def allow_paid(self) -> bool:
        return self.daily_usd > 0 and self.monthly_usd > 0


@dataclass
class Plan:
    deployments: list[Deployment]
    limits: PaidLimits
    warnings: list[str]
    unused: list[str]             # key names that would switch on another provider
    raw: dict

    @property
    def usable(self) -> list[Deployment]:
        """What can answer today, given the spending limit."""
        return [d for d in self.deployments if d.free or self.limits.allow_paid]

    def summary(self) -> str:
        names = list(dict.fromkeys(
            f"{d.provider} ({d.model.rsplit('/', 1)[-1]}{'' if d.free else ', paid'})" for d in self.usable))
        return " > ".join(names)


def load_models(path: Path | None = None, settings: Settings | None = None) -> dict:
    """models.yaml with the choices from the admin page applied on top."""
    path = path or MODELS_PATH
    if not path.exists():
        raise ModelsConfigError(f"missing {path}")
    try:
        raw = _read_yaml_clean(path)
    except yaml.YAMLError as exc:
        raise ModelsConfigError(f"{path.name} is not valid YAML: {exc}") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("providers"), dict):
        raise ModelsConfigError(f"{path.name} needs a 'providers' section")
    settings = settings or Settings.load()
    for name in ("paid_daily_limit_usd", "paid_monthly_limit_usd"):
        if getattr(settings, name) is not None:
            raw[name] = getattr(settings, name)
    store = KeyStore()
    if store.exists and store.active().mode == "free_only":
        raw["paid_daily_limit_usd"] = 0
    return raw


def provider_title(raw: dict, provider: str) -> str:
    entry = raw["providers"].get(provider) or {}
    return str(entry.get("title") or provider.replace("_", " ").title())


def paid_limits(raw: Mapping) -> PaidLimits:
    values = []
    for name in ("paid_daily_limit_usd", "paid_monthly_limit_usd"):
        try:
            value = float(raw.get(name) or 0)
        except (TypeError, ValueError):
            value = math.nan
        if not math.isfinite(value) or value < 0:
            raise ModelsConfigError(f"{name} must be a number such as 0.25")
        values.append(value)
    return PaidLimits(*values)


def find_keys(prefix: str, env: Mapping[str, str]) -> list[str]:
    """PREFIX, PREFIX_1, PREFIX_2, ... that have a value, in numeric order.
    The same key entered twice counts once."""
    pattern = re.compile(re.escape(prefix) + r"(?:_(\d+))?")
    found = [(int(m.group(1) or 0), name) for name in env if (m := pattern.fullmatch(name)) and env[name].strip()]
    by_value: dict[str, str] = {}
    for _, name in sorted(found):
        by_value.setdefault(env[name].strip(), name)
    return list(by_value.values())


def bundled_prices() -> dict:
    """LiteLLM's price table, read without the slow import of litellm itself."""
    spec = importlib.util.find_spec("litellm")
    if not spec or not spec.origin:
        return {}
    path = Path(spec.origin).parent / "model_prices_and_context_window_backup.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _price(model: str, params: Mapping, prices: Mapping) -> float | None:
    """Rough cost of a chat request, for ranking. Chat prompts here are far longer
    than the answers, so input counts ten times."""
    info = {**(prices.get(model) or prices.get(model.split("/", 1)[-1]) or {}), **params}
    cost_in, cost_out = info.get("input_cost_per_token"), info.get("output_cost_per_token")
    if not cost_in or not cost_out:
        return None
    return 10 * float(cost_in) + float(cost_out)


def build_plan(raw: dict, env: Mapping[str, str], prices: Mapping | None = None) -> Plan:
    limits = paid_limits(raw)
    warnings: list[str] = []
    unused: list[str] = []
    free: list[tuple] = []
    paid: list[tuple] = []
    for provider, entry in raw["providers"].items():
        if not isinstance(entry, dict) or not isinstance(entry.get("models"), list) or not entry["models"]:
            raise ModelsConfigError(f"provider '{provider}' needs a list of models")
        if unknown := set(entry) - KNOWN_FIELDS:
            raise ModelsConfigError(f"provider '{provider}' has unknown settings: {', '.join(sorted(unknown))}")
        prefix, params, is_free = entry.get("key"), entry.get("params") or {}, entry.get("free") is True
        keys = find_keys(prefix, env) if prefix else [""]
        if not keys:
            unused.append(prefix)
            continue
        for model in entry["models"]:
            row = (provider, model, keys, params, int(entry.get("max_prompt_tokens") or 0))
            if is_free:
                free.append(row)
                continue
            if prices is None:
                prices = bundled_prices()
            price = _price(model, params, prices)
            if price is None:
                warnings.append(f"{model} is skipped: its price is unknown, so the spending limit could not hold. "
                                "Add input_cost_per_token and output_cost_per_token under params.")
            else:
                paid.append((price, row))

    ranked = free + [row for _, row in sorted(paid, key=lambda item: item[0])]
    deployments = [
        Deployment(provider, model, key, position < len(free), position + 1, params, largest)
        for position, (provider, model, keys, params, largest) in enumerate(ranked) for key in keys
    ]
    if paid and not limits.allow_paid:
        names = ", ".join(dict.fromkeys(provider_title(raw, row[0]) for _, row in paid))
        warnings.append(f"there are paid keys ({names}), but they are not used: "
                        "the spending limit is 0 or the key list allows only free models.")
    return Plan(deployments, limits, warnings, unused, raw)


def litellm_config(plan: Plan, master_key_env: str = "LITELLM_MASTER_KEY") -> dict:
    """Holds the names of keys only; LiteLLM reads the values from the environment."""
    return {
        "model_list": [d.to_litellm() for d in plan.deployments],
        "router_settings": {"num_retries": 0, "disable_cooldowns": True},     # rotator.py does this part
        "litellm_settings": {**(plan.raw.get("litellm_settings") or {}), "callbacks": ["discordbot.proxy.usage_hook"]},
        "general_settings": {"master_key": f"os.environ/{master_key_env}"},
    }
