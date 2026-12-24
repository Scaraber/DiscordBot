"""Humanize runtime failures — users should see causes, not tracebacks."""
from __future__ import annotations

HINTS: list[tuple[tuple[str, ...], str]] = [
    (("cli not found", "clinotfounderror", "claude code not found"),
     "The kernel runtime is missing. Reinstall it with:  pip install --force-reinstall claude-agent-sdk  "
     "(or set kernel.cli_path in config/config.yaml)."),
    (("401", "authentication", "invalid_api_key", "invalid x-api-key", "unauthorized"),
     "A key was rejected (expired or invalid). If this mentions the proxy, check LITELLM_MASTER_KEY in .env; "
     "if it mentions a provider, check that provider's key on the admin page."),
    (("429", "rate limit", "quota", "resource_exhausted", "exceeded"),
     "My AI providers are all busy or out of free quota right now. Try again in a minute; daily free quotas "
     "refill overnight. (Bot owner: add a key or allow some paid use on the admin page.)"),
    (("connection refused", "econnrefused", "cannot connect", "connect call failed", "connection error"),
     "Can't reach the LiteLLM proxy. Start it with scripts/run_proxy.bat (or let the bot auto-start it: "
     "run.auto_start_proxy: true in config/config.yaml)."),
    (("timeout", "timed out"),
     "The model call timed out — proxy or provider is slow/unreachable. Check the proxy terminal for details."),
    (("model_not_found", "invalid model", "no deployments"),
     "The configured model name doesn't exist on the proxy. kernel.model in config.yaml must be "
     "chat-default, the model_name the proxy is set up with."),
]


def humanize(error_text: str) -> str:
    lowered = (error_text or "").lower()
    for needles, hint in HINTS:
        if any(n in lowered for n in needles):
            return hint
    return f"Unexpected failure: {error_text[:300]}"
