# v4 — Agent Kernel bot (see ../ARCHITECTURE.md)

## One-time setup

```
pip install -r requirements.txt
npm install -g @anthropic-ai/claude-code     # kernel CLI runtime (or set kernel.cli_path)
```

`.env` (repo root):

```
DISCORD_TOKEN=...                 # only needed for --discord
LITELLM_MASTER_KEY=sk-anything    # INVENT this — it's the admin password for YOUR proxy,
                                  # not something you obtain anywhere
GOOGLE_API_KEY_1=...
GOOGLE_API_KEY_2=...              # one env var per key (see config/models.yaml)
```

## Run — one command

```
run --cli                  # chat in the terminal (proxy auto-starts)
run --discord              # Discord bot
run --cli --kernel mock    # offline smoke test: no keys, no proxy, no CLI needed
```

(`run.bat` on Windows, `./run.sh` on Linux/Pi — both just call `python -m src.main`.)

Preflight checks run first and fail with fixes, not tracebacks: missing env keys
referenced by models.yaml, missing kernel CLI, unreachable proxy (auto-started if
`run.auto_start_proxy: true`). Runtime failures are humanized too — expired/invalid
keys (401), exhausted quotas (429), proxy down, wrong model name.

## Who listens where (endpoints)

The bot exposes **no API**. Layers talk via plain Python calls + an in-process
event bus; the kernel is a stdio subprocess. Network surface:

| Port | What | Who uses it |
|---|---|---|
| — | Discord websocket (outbound) | the Discord adapter |
| — | stdin/stdout | the CLI adapter |
| localhost:4000 | LiteLLM proxy (its own admin API: /health, /model/info...) | the bot (model calls); you (debugging) |
| localhost:8080 | dashboard (planned) | you |

## Layout

```
src/
  kernel/          KernelPort + claude_agent_sdk adapter (+ mock, opencode stub)
  gateway/         envelope + adapters/discord + adapters/cli
  sessions/        convo<->kernel-session map, rate limits, hot-swap, eviction
  orchestrator/    context builder + response composer + typed actions (thin!)
  bus/             asyncio pub/sub
  services/        personas (live) · memory (interface, mem0 TODO) · forge (TODO) · imagegen (TODO)
  telemetry/       logging (usage store + dashboard TODO)
  preflight.py     startup checks + proxy auto-start
  errors.py        failure -> human-readable fix
```

Commands: Discord `/persona`, `/health` (slash) · CLI `/personas`, `/persona <name>`, `/health`, `/quit`.
