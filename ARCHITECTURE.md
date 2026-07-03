# Discord AI Bot — Architecture v4 "Agent Kernel"

The current architecture (v4 "Agent Kernel"). Implemented in `src/`.

**The v4 shift:** in v3 we *copied the patterns* of opencode/Claude Code and planned to write our own agent core. In v4 we don't write an agent core at all. We **adopt an existing, maintained agent harness wholesale as a kernel** and build our infrastructure around it — the same relationship an OS has to userland. Everything ChatGPT's review asked for (tool executor, planner, session manager, compaction) already exists inside that kernel, hardened by Anthropic; our code shrinks to adapters and services.

---

## 0. The kernel: Claude Agent SDK (what it is)

The [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python) is the engine of Claude Code, officially packaged as a library (`pip install claude-agent-sdk`). It is the maintained, legal descendant of "the leaked framework" — the March 2026 npm leak exposed Claude Code's 512k-line source, and this SDK is that same harness productized. What it provides out of the box:

| Kernel capability | Replaces (from ChatGPT feedback) |
|---|---|
| Agent loop with interleaved reasoning | Planner — the loop plans, decomposes, self-corrects |
| Tool dispatch + permission system (allow/deny/ask per tool) | Tool Execution layer |
| Subagents (spawn scoped child agents) | Task graph / worker decomposition |
| **Native SKILL.md support** (Agent Skills standard, progressive disclosure) | Skills engine internals |
| Context management + auto-compaction | Context window babysitting |
| Sessions (create, resume, fork) | Half of Session Manager |
| Hooks: `PreToolUse`, `PostToolUse`, `UserPromptSubmit`, `Stop`, `SessionStart/End` | Interception points for telemetry, guardrails, memory extraction |
| Custom tools as **in-process Python functions** (in-process MCP) | Plugin API for our services |
| MCP client (external tool servers) | Future integrations for free |

**"On my side" audit** — everything runs on your hardware:

- The SDK is a local library; under the hood it drives the Claude Code runtime as a managed local subprocess. No vendor cloud in the control path.
- Sessions, memory, personas, skills, logs: local files/SQLite under `./data`.
- The **only outbound traffic is model inference**, and we point it at our own self-hosted LiteLLM proxy (`ANTHROPIC_BASE_URL`), which forwards to whichever provider we choose — including a fully local Ollama. Documented pattern: [LiteLLM × Claude Agent SDK](https://docs.litellm.ai/docs/tutorials/claude_agent_sdk).
- Caveat, stated honestly: the SDK is source-published but Anthropic-licensed, not OSI open source, and it is "Claude-shaped" — it speaks the Anthropic Messages API (LiteLLM translates for other providers).

**Hedge — the Kernel Port.** The kernel sits behind a small interface so it can be swapped without touching the rest of the system (same trick as `MemoryProvider` in v3):

```python
class KernelPort(Protocol):
    def open_session(conversation_id, persona, tools, hooks) -> Session
    def send(session, prompt_blocks) -> stream[events]   # text / tool-use / done
    def cancel(session)
```

Two planned adapters: `claude_agent_sdk` (default, in-process) and `opencode` (HTTP client to `opencode serve` — opencode is fully OSS, multi-provider native, equally actively maintained; it costs a second runtime (Bun/TS) on the box). If opencode outpaces the SDK, the swap is one adapter.

> Do **not** build on the mirrored leaked source itself — it's proprietary code and a license violation; clean-room rebuilds (e.g. Claw Code) or the official SDK are the legitimate routes.

---

## 1. System overview

```
 Discord    Telegram   Web    CLI            (channels)
    └──────────┴────────┴──────┘
               GATEWAY                        message envelope · capabilities
                  │
              EVENT BUS                       async pub/sub, in-process
                  │
   ┌── SESSION MANAGER ──┐                    convo↔kernel-session · limits · cancel
   │                     │
   │   ORCHESTRATOR (thin)                    context builder · response composer
   │        │
   │   ╔════▼═══════════════════╗    ┌──────────────────┐
   │   ║  AGENT KERNEL (adopted)║───▶│ SERVICES (ours)  │
   │   ║  loop · planner        ║    │ memory (mem0)    │
   │   ║  tools+permissions     ║    │ personas         │
   │   ║  skills · hooks        ║    │ skill forge      │
   │   ╚════════╤═══════════════╝    │ image worker+Q   │
   │            │                    └──────────────────┘
   │      LITELLM PROXY (self-hosted)         keys · priority · cooldown · fallback
   │            │
   │   Claude · Gemini · DeepSeek · Qwen · Kimi · GLM · Ollama
   │
 TELEMETRY                STORAGE: SQLite · Chroma · files ./data
```

Ownership rule: **pink components are adopted, purple are written by us, and ours must stay thin.** If a purple box grows an agent loop, we've failed.

## 2. Gateway & channels (unchanged from v3)

Discord adapter → common message envelope (user, content, attachments, reply chain, last-N context, capability list). All Discord capabilities from v3 §2 stand (polls, embeds, Components V2, reactions, threads, slash commands, mentions; poll+attachment can't share a message). Future adapters: Telegram, web, CLI — they only ever see the envelope.

## 3. Event bus

In-process asyncio pub/sub (a `dict[topic, list[handler]]`, not Kafka). Events: `MessageReceived`, `ReactionAdded`, `PollClosed`, `ImageRequested/Finished`, `MemoryUpdated`, `ModelCooldown`, `SkillCreated`. Why: decouples slow work from the reply path and gives background jobs a spine. Upgrade path if we outgrow one process: swap the bus impl for Redis pub/sub — subscribers don't change.

## 4. Session manager (separate from the core, per feedback)

Owns: conversation↔kernel-session mapping (create/resume/fork via kernel), per-user & per-channel rate limits, in-flight task registry, cancellation, typing-indicator lifecycle, stream buffering into ≤2000-char Discord chunks. Knows nothing about prompting.

## 5. Orchestrator (deliberately thin)

Two responsibilities, ~200 lines, no god object:

- **Context builder:** persona header + memory hits (author + mentioned users) + channel capability note + envelope context → prompt blocks for the kernel. Planning is NOT done here — the kernel's loop plans.
- **Response composer:** kernel output events → typed actions (`say`, `embed`, `poll`, `image`, `react`, `mention`, `create_thread`) → gateway. Degrades actions the channel can't render.

## 6. Services (our code, plugged into the kernel as in-process tools)

Each service = plain Python module + tool definitions registered through the Kernel Port. The kernel is the only tool executor; services never run agent loops.

- **Memory** — `MemoryProvider` interface, mem0 OSS default (unchanged from v3 §6): per-user facts, caps, aliases, RAG search. Kernel tools: `memory_search`, `memory_save`, `memory_profile`. The `Stop` hook fires post-turn extraction (cheap model) through the bus — off the reply path.
- **Personas** — `PERSONA.md` files, hot-swap per conversation, CRUD tools, versioned by file copy (v3 §5). Injected as the session's system-prompt header at `open_session`.
- **Skill forge** — skills are native to the kernel (SKILL.md folders in `data/skills/`); the forge is *our* authoring service with the search-first rule: (1) search anthropics/skills + agentskills.io + GitHub, (2) copy/adapt, (3) only then write, (4) sandbox test, (5) land in `pending/` for `/skills approve`. A `PreToolUse` hook blocks unapproved skills — the guardrail is now kernel-enforced, not convention.
- **Image worker + job queue** — per feedback: generation never blocks conversation. `image` tool enqueues → SQLite-backed asyncio queue → worker calls LiteLLM (`image-gen` tagged deployments) → `ImageFinished` on the bus → gateway uploads attachment. Same queue serves memory indexing and summarization jobs. Redis/RQ upgrade path if multi-process.

## 7. Model plane — LiteLLM proxy (self-hosted)

v3's router, promoted to a standalone local proxy process because the kernel speaks Anthropic-format to one URL:

- Kernel → `ANTHROPIC_BASE_URL=http://localhost:4000` → LiteLLM translates to any provider (this is the provider-adapter layer from the feedback: `chat/stream/embeddings/vision/images` per provider, router never sees provider-specific APIs).
- Key rotation, priority (`order`), per-key cooldown on 429, cross-provider fallback chains, tags (`chat`, `cheap`, `vision`, `image-gen`), budgets/spend tracking per key — all config in `config/models.yaml`, zero routing code.
- Providers: Claude, Gemini/Gemma, DeepSeek, Qwen, Kimi, GLM, Groq, OpenRouter, Ollama (local).

## 8. Telemetry (per feedback)

- Structured JSON logs; every kernel hook emits a trace span (`PreToolUse`/`PostToolUse` = tool timing, `Stop` = turn latency).
- Cost & token accounting comes free from the LiteLLM proxy (per key, per model, per day).
- Prompt history: kernel session transcripts already persist locally; `/health` slash command surfaces key cooldown states + queue depth.
- Optional self-hosted Langfuse via env flag — not required on a Pi.

## 9. Storage

Unchanged: SQLite (sessions map, queue, telemetry), Chroma embedded (memory vectors), plain files (`data/personas/`, `data/skills/`, kernel transcripts). All under `./data`, git-friendly, portable Pi↔cloud.

## 10. Feedback → design mapping

| Review point | v4 answer |
|---|---|
| Tool execution layer | Kernel-owned dispatch + permissions; services declarative |
| Event bus | §3, in-process, Redis upgrade path |
| Session manager out of core | §4, separate component |
| Provider adapters | LiteLLM proxy (§7) |
| Observability | §8, hooks + proxy accounting |
| Job queue (images etc.) | §6 image worker + shared queue |
| Planner / task graph | Kernel loop + subagents; no custom planner to maintain |
| Agent-core god object | Core is adopted (kernel); ours is a ~200-line orchestrator |

## 11. Repo layout

```
src/
  gateway/        # envelope + adapters/discord/
  bus/            # asyncio pub/sub
  sessions/       # session manager
  orchestrator/   # context builder + response composer (thin!)
  kernel/         # KernelPort + adapters/claude_agent_sdk/ + adapters/opencode/
  services/       # memory/ personas/ forge/ imagegen/
  telemetry/
config/           # config.yaml · models.yaml (LiteLLM)
data/             # personas/ skills/ memory/ queue.db sessions.db
```

## 12. Build order

1. LiteLLM proxy + models.yaml (standalone value immediately)
2. Kernel adapter (Claude Agent SDK behind KernelPort) — hello-world session via proxy
3. Gateway/Discord + session manager + orchestrator (parity with src_2)
4. Personas → Memory (mem0) → event bus wiring
5. Skills native + forge with approval hook
6. Image worker + queue; telemetry polish
7. Optional: opencode adapter as the swap-proof test of KernelPort
