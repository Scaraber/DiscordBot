# How the bot works

```
Discord ─┐                                                  ┌─ personas, skills,
         ├─ channels/ ─ envelope ─ orchestrator/ ─ kernel/ ─┤  history, web search
Terminal ┘                             │            │       └─ (tools/)
                                    actions    LiteLLM proxy ─ Gemini, DeepSeek, Claude, ...
```

One message is one turn:

1. A **channel** (`channels/discord`, `channels/terminal.py`) turns the platform's message into a
   `MessageEnvelope`: text, attachments, reply chain, recent messages, and what the channel can show.
2. The **orchestrator** checks the rate limit and the person's allowance, picks the persona, builds the prompt and sends it to the
   conversation's session. Turns in one conversation run one at a time.
3. The **kernel** is the Claude Agent SDK. It runs the agent loop and calls our tools. It talks to the
   local **LiteLLM proxy**. Our `rotator.py` runs inside it and picks the key: free ones first, then the
   cheapest paid one within the spending limits, moving on until one answers.
4. The **composer** turns the reply into actions. Lines such as `[[poll: Q? | a | b]]` become polls,
   reactions or threads, and turn into plain text where a channel can't show them.
5. The channel renders the actions.

## Code

| Path | What it does |
|---|---|
| `main.py` | Command line, wiring |
| `config.py` | Reads `config/config.yaml` and `.env` |
| `preflight.py` | Startup checks, starts the model proxy |
| `channels/` | Discord, terminal, the shared envelope, channel history |
| `orchestrator/` | One turn: `core`, `prompt`, `composer`, `actions` |
| `kernel/` | `port` (interface), `claude` (real), `mock` (offline tests) |
| `models.py`, `proxy.py`, `proxy_runner.py` | Which models can be used, the proxy process, starting and restarting it |
| `rotator.py`, `rotation.py` | Tries keys in order, remembers why one failed and until when |
| `keystore.py` | Encrypted keys and key lists |
| `usage.py`, `limits.py` | What answers cost, how much each person may write |
| `chatlog.py`, `settings.py`, `status.py` | Chat history, choices from the admin app, "the bot is running" |
| `admin/` | The admin app: `server` (sign-in, protection), `api`, `static/` (the pages, no build step) |
| `sessions.py` | Conversation to session map, active persona, rate limit |
| `personas.py`, `skills.py` | Stores for `data/personas` and `data/skillpack` |
| `tools/` | Tools the agent can call: personas, skills, history, web search, running Python |
| `sandbox.py`, `sandbox_worker.py` | Runs that Python in isolation |
| `secrets.py`, `errors.py` | Masks keys in replies, readable error hints |

A new channel needs an adapter that builds a `MessageEnvelope` and renders actions. A new tool goes
into `tools/` and is added to `build_tools`.

## Security rules

Chat messages are untrusted input.

- Built-in agent tools are an allowlist: `Skill` and `Read`, and `Read` only opens approved skills.
- `@path` in a message is never expanded into a file.
- The bot can't change its own code. It writes personas and pending skills, nothing else.
- Code people ask the bot to run is treated as hostile. It runs in a Python compiled to WebAssembly, which can
  only compute and print: no network, no files beyond Python's own library (read-only), no other programs. Each run
  gets a new process without any keys, and has limits on time, memory and output (`sandbox` in the config). That
  process runs under the bot's own account, so an unknown flaw in the WebAssembly runtime (wasmtime) is what
  remains: keep that library up to date.
- Skills need approval by a server administrator, and approval strips everything that could run commands.
- The agent process doesn't get the Discord token or provider keys, and known keys are masked in replies.
- The model proxy listens on 127.0.0.1 only.

- The admin app is a separate process on 127.0.0.1. It gives out a one-time link, checks where each request
  comes from, loads nothing from other sites, and never sends a key's value to the page.
- Saved keys are encrypted, and the master key is kept apart from them.

The bot, the proxy and the admin app share `data/runtime/`: SQLite for usage and chats, JSON for settings.
The bot notices new keys or settings and restarts the proxy between answers.

## Not built yet

Image generation (the bot answers `[[image: ...]]` with a placeholder), long-term memory about people, and more:
see [plan.md](plan.md) for what the bot should do.
