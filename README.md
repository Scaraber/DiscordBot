# Discord AI Bot

A personality-driven AI chat bot built on an adopted **agent kernel**
(Claude Agent SDK — the Claude Code engine) with a self-hosted **LiteLLM proxy**
rotating API keys across providers (Gemini, DeepSeek, Qwen, Claude, Ollama, ...).

Talks on **Discord** and in your **terminal**; creates and hot-swaps its own
personas; pulls channel history on demand; degrades polls/images gracefully
per channel. Full design: [ARCHITECTURE.md](ARCHITECTURE.md) · diagram:
[architecture.svg](architecture.svg) · code guide: [src/README.md](src/README.md)

## Quick start

```
pip install -r requirements.txt
npm install -g @anthropic-ai/claude-code     # kernel runtime (bundled in some wheels)
```

`.env` in the repo root:

```
DISCORD_TOKEN=...                 # only for --discord
LITELLM_MASTER_KEY=sk-anything    # you INVENT this (admin key for your own proxy)
GOOGLE_API_KEY_1=...              # one env var per key; see config/models.yaml
```

Run (proxy auto-starts):

```
.\run --cli                  # chat in the terminal
.\run --discord              # Discord bot
.\run --cli --kernel mock    # offline smoke test, needs nothing
make test                     # test suite
```

Config: `config/config.yaml` (behavior) · `config/models.yaml` (models & key rotation)
Data: `data/personas/` · `data/skills/` — plain files, git-friendly.
