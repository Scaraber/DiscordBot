# Discord AI Bot

A personality-driven AI chat bot built on an adopted **agent kernel**
(Claude Agent SDK — the Claude Code engine) with a self-hosted **LiteLLM proxy**
rotating API keys across providers (Gemini, DeepSeek, Qwen, Claude, Ollama, ...).

Talks on **Discord** and in your **terminal**; creates and hot-swaps its own
personas; pulls channel history on demand; degrades polls/images gracefully
per channel. Runs Python for people in a sealed sandbox. How it works: [docs/architecture.md](docs/architecture.md) ·
what it should do: [docs/plan.md](docs/plan.md)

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

Then open the admin app and paste your keys there:

```
.\run --admin                # opens in your browser (with uv, installs what is missing first)
```

It needs a Discord token, which is checked with Discord as you add it, and at least one AI key. These are free:
[Google](https://aistudio.google.com/apikey), [Groq](https://console.groq.com/keys),
[Z.ai](https://z.ai/manage-apikey/apikey-list), [OpenRouter](https://openrouter.ai/keys).

```
.\run --discord              # Discord bot
.\run --cli                  # chat in the terminal
.\run --cli --kernel mock    # offline smoke test, needs nothing
uv run pytest                # test suite
```

Back up personas, skills and usage records: `uv run python -m discordbot.backup create`
(restore with `... restore FILE`, bot stopped). Keys are not included.

## The admin app

`run --admin` starts Backstage, a private web app for the bot's owner: chats, personalities, the
full prompt, skills, keys, spending and people. Most changes apply from the next message. Ctrl+K
finds any page, chat or personality. It runs while you use it and stops after 15 minutes without use.

**Keys** are saved encrypted (AES-256-GCM) in `.discord-bot/keys.db` in your home folder. The key
that opens them sits elsewhere: in the password store of Windows or macOS, on Linux in
`~/.config/discord-bot/master.key`. The app can never show a saved key again. Malware that runs
under your own account could still get at them.

**Cost.** Free models answer first. If one fails or is out of quota, the next takes over within
the same message, and paid ones come last, cheapest first. Paid use is off until you set a daily
limit on the Spending page, and stops at the monthly one ($5 unless you change it). Also
set a limit at each paid provider: the bot can't count what a key is used for elsewhere.

**People** get 30 messages per 5 hours and 200 per week, and heavy messages count more. Change it,
switch it off, or reset someone on the People page. `/usage` in Discord shows a person their own.

**Chats** with the bot are kept for 30 days so that you can read them. Tell your server, or set it to 0.

Free Gemini quota comes with conditions: Google may use the messages to improve its products, and
a bot offered to people in the EEA, Switzerland or the UK
[may only use the paid service](https://ai.google.dev/gemini-api/terms).

Keys in a `.env` file (see `.env.example`) still work, and the app offers to move them.

## Run it all day for free

[deploy/oracle/README.md](deploy/oracle/README.md) sets up a locked-down Always Free
server at Oracle. After that, `.\server` on your PC controls it.

## Running code

Ask the bot to run or work out something and it can write Python and run it. The code can't reach your computer,
your keys or the internet, and stops after 10 seconds. It has Python's standard library only. The first start
downloads the sandbox (15 MB). Limits and the off switch: `sandbox` in `config/config.yaml`.

## Maintenance

Update libraries: `uv lock --upgrade`, then
`uv export --no-dev --no-hashes --no-annotate --no-header -o requirements.txt`.

Config: `config/config.yaml` (behavior) · `config/models.yaml` (providers and models, in order)
Made while running: `data/runtime/` (chats, usage, settings from the admin app)
Data: `data/personas/` · `data/skillpack/` (plain files) · Code: `discordbot/`
