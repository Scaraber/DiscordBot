# Discord AI Bot

A personality-driven AI chat bot built on an adopted **agent kernel**
(Claude Agent SDK — the Claude Code engine) with a self-hosted **LiteLLM proxy**
rotating API keys across providers (Gemini, DeepSeek, Qwen, Claude, Ollama, ...).

Talks on **Discord** and in your **terminal**; creates and hot-swaps its own
personas; pulls channel history on demand; degrades polls/images gracefully
per channel. Full design: [ARCHITECTURE.md](ARCHITECTURE.md) · diagram:
[architecture.svg](architecture.svg) · code guide: [src/README.md](src/README.md)

## Quick start

Needs Python 3.12 or newer. With [uv](https://docs.astral.sh/uv/) (recommended):

```
uv sync                      # creates .venv with the exact tested versions
```

or with plain pip, inside a virtual environment:

```
pip install -r requirements.txt
```

The Claude Code runtime ships inside `claude-agent-sdk`, so no npm install is needed.

`.env` in the repo root, or better in `.discord-bot/.env` in your home folder
(`C:\Users\you\.discord-bot\.env`), away from the bot's files. If both exist, the
home folder one is used:

```
DISCORD_TOKEN=...                 # only for --discord
LITELLM_MASTER_KEY=sk-anything    # you INVENT this (admin key for your own proxy)
GOOGLE_API_KEY_1=...              # one env var per key; see config/models.yaml
```

Run (proxy auto-starts):

```
.\run --cli                  # chat in the terminal (with uv, installs what is missing first)
.\run --discord              # Discord bot
.\run --cli --kernel mock    # offline smoke test, needs nothing
make test                     # test suite
```

Back up personas, skills and usage records: `uv run python -m src.backup create`
(restore with `... restore FILE`, bot stopped). Keys are not included.

## Run it all day for free

[deploy/oracle/README.md](deploy/oracle/README.md) sets up a locked-down Always Free
server at Oracle. After that, `.\server` on your PC controls it.

## Maintenance

Update libraries: `uv lock --upgrade`, then
`uv export --no-dev --no-hashes --no-annotate --no-header -o requirements.txt`.

Config: `config/config.yaml` (behavior) · `config/models.yaml` (models & key rotation)
Data: `data/personas/` · `data/skills/` — plain files, git-friendly.
