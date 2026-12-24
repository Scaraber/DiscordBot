# What the bot should do

The intended design that isn't built yet, taken from the original v4 design document. What exists today is in
[architecture.md](architecture.md). The full original is in git history:
`git show e772e71:ARCHITECTURE.md`.

## Principles

- **Adopt the agent, don't write one.** The Claude Agent SDK owns the loop, planning, tool calls, sessions and
  context compaction. Our code is channels, a thin orchestrator (about 200 lines) and tools. If our code grows an
  agent loop, something went wrong.
- **The kernel stays replaceable** behind `kernel/port.py`.
- **Everything runs on your hardware.** Data is local files under `data/`, portable between a Pi and a cloud
  server. Models are reached through the local LiteLLM proxy.
- **Reuse before writing.** Copy or adapt tested solutions first; this also applies to skills the bot makes.
- **Slow work never blocks a reply.**

## Memory about people

- Remembers facts per user, with a size cap per user and pruning, and knows nicknames (user id to aliases).
- Before a turn, the most relevant notes about the author and mentioned users go into the prompt.
- After a turn, a cheap model extracts new facts in the background.
- Agent tools: `memory_search`, `memory_save`, `memory_profile`.
- Planned backend: [mem0](https://github.com/mem0ai/mem0) with embedded Chroma and SQLite under `data/memory`.

## Image generation

- `[[image: ...]]` puts a job in a SQLite-backed queue, so chat goes on while the image is made.
- A worker calls the LiteLLM image route (`image-gen` models in `config/models.yaml`) and the bot uploads the
  result as an attachment, never in the same message as a poll, which Discord doesn't allow.
- Daily quota per user, set in the config.
- The same queue can run memory indexing and summaries.

## Skills

Finding, installing, writing and approving skills works today. Still planned: try a new skill in a throwaway
sandboxed session before it is offered for approval.

## Channels and Discord features

- More channels: Telegram and web. Each only builds a `MessageEnvelope` and renders actions.
- Rich Discord output: embeds and Components V2.
- React to events other than messages: reactions added, polls closed.

## Background events

Memory, images and the events above need a small in-process publish/subscribe bus: message received, reaction
added, poll closed, image requested and finished, memory updated, model on cooldown, skill created, turn completed.
Redis could replace it, and the job queue, if the bot ever runs as several processes.

## Monitoring

- Structured JSON logs with timing per tool call and per turn.
- Cost and tokens per key, model and day, from the LiteLLM proxy.
- `/health` also shows keys on cooldown and the length of the job queue.
- A local dashboard, and optionally self-hosted Langfuse.

## Alternative kernel

An adapter for [opencode](https://github.com/anomalyco/opencode) (`opencode serve`, over HTTP) as a fully open
source, multi-provider alternative. It needs a second runtime on the machine and proves that the kernel can be swapped.

## Suggested order

1. Memory, with the background events it needs
2. Image worker and queue
3. Monitoring
4. Optional: opencode adapter
