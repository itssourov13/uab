# Phase 4 Architecture Freeze — UniversalAIBridge

**Milestone:** Phase 4.0 (documentation only)  
**Status:** Frozen design for additive autonomous capability  
**Gateway:** Phase 1–3 remains the stable OpenAI-compatible product  

This document freezes the architecture approved for evolving the **public UAB project** into a platform that can support fully autonomous agent workflows **without** collapsing the gateway boundary.

---

## Architecture invariants

| # | Invariant |
|---|-----------|
| **1** | `src/uab` remains **gateway-only**. |
| **2** | UAB **never executes tools** (no shell, scanners, FS, network, or browser-as-agent-tool inside the gateway). |
| **3** | Autonomous **Runtime is additive** and independently installable/runnable. |
| **4** | Existing **OpenAI-compatible HTTP API** remains the primary LLM interface. |
| **5** | **Client/runtime-owned history** remains authoritative (not the web UI transcript). |
| **6** | **Gateway tests** (~280+) are a permanent regression gate and must stay green. |
| **7** | **Runtime tests** (future) are isolated from the gateway test suite. |
| **8** | Existing **providers/adapters** are not rewritten for the runtime. |
| **9** | Runtime is **provider-agnostic** (talks to UAB via `base_url` + model ids). |
| **10** | Vertical capabilities (cyber, coding, research) are **scoped tools / plugins / policy packs**, not a single hardcoded agent inside UAB. |

---

## Public project shape

```text
                 PUBLIC UAB PROJECT
                         │
        ┌────────────────┴────────────────┐
        │                                 │
   UAB Gateway                      Autonomous Runtime
   Phase 1–3 (src/uab)              Phase 4+ (separate package)
        │                                 │
   LLM translation                  Brain / Planner
   Tool protocol                    Memory / Tasks
   Provider adapters                Policy
   Sessions                         Tool registry
   OpenAI-compatible API            Loop orchestration
        │                                 │
        └──────────────┬──────────────────┘
                       │ (Runtime only)
                 Tool Executor
             ┌─────────┼─────────┐
             ↓         ↓         ↓
          Terminal   Browser   Scanner / plugins
                       │
                  Observations → Runtime → … → Final report
```

External clients (Hermes-like, OpenHands-like, SDKs, HackerAI-like UIs, custom agents) may use **only the gateway**. The runtime is a first-party **optional** consumer of that same API.

---

## Component responsibilities

### UAB Gateway (`src/uab`)

- OpenAI-compatible `/v1/chat/completions`, `/v1/models`, `/health`
- Provider routing (ChatGPT / Gemini / Grok adapters)
- Web-session transport (ManagedBrowserMode; future ExistingBrowserMode)
- Tool-call **translation** (protocol, parse, validate, `tool_choice`, `role=tool` context)
- Session isolation (`session_id`)
- Error contract & optional observability
- **Does not:** plan tasks, execute tools, store durable agent memory, enforce FULL_ALLOW/ASK/DENY for side effects

### Autonomous Runtime (future package, outside `src/uab`)

- Task lifecycle, planning/reasoning orchestration
- Memory, checkpoints, resume/cancel, budgets
- Policy engine (FULL_ALLOW / ASK / DENY + scope)
- Tool registry and loop
- Report generation
- Talks to UAB only via OpenAI-compatible HTTP

### Tool Executor (future, outside `src/uab`)

- Actual side effects under policy (terminal, agent-browser, HTTP, scanners, files, etc.)
- Returns observations to the runtime (never to the gateway as an execution request)

---

## Trust boundaries

| Boundary | Rule |
|----------|------|
| Operator → Runtime | Scope, credentials, approval channel, kill switch |
| Runtime → UAB | Model I/O only; no execution privilege |
| Runtime → Executor | Gated by policy + scope + budgets |
| Gateway → Web LLM UI | User-owned login; untrusted model text |

---

## Data flow (autonomous mode)

```text
User / UI → Runtime (task + scope + policy)
         → POST UAB /v1/chat/completions (messages, tools, session_id)
         → Web model → tool_calls | text
         → Runtime policy → Executor (if allowed)
         → observation → role=tool on runtime history
         → POST UAB again → … → final report
```

**Manual mode:** any client drives each completion against the gateway without the runtime.

---

## Autonomous loop (runtime-owned)

```text
VALIDATE_SCOPE → REASON → TOOL_CALLS? → AUTHORIZE → EXECUTE
    → OBSERVE → UPDATE_MEMORY → CHECK_STOP → REASON … → FINALIZE
```

- **Continue:** budgets remain, not cancelled, and the model requested tools (or policy says continue).
- **Stop:** final assistant text without tools, success criteria, max iterations, timeout, cancel, or fatal policy/error.

UAB participates only as the LLM + tool_calls translation hop.

---

## Ownership matrix

| Concern | Owner |
|---------|--------|
| `session_id` / browser page for LLM UI | Gateway |
| `task_id`, checkpoints, cancel | Runtime |
| Conversation messages sent to UAB | Client or Runtime (authoritative) |
| Tool allow-list for a turn | Client/Runtime (sent as `tools`) |
| Tool **execution** | Executor via Runtime policy |
| Findings / final report | Runtime |

---

## Policy boundary

- **FULL_ALLOW / ASK / DENY** enforced at the **executor** edge by the runtime policy engine.
- Gateway continues to reject unknown tool **names** and invalid schemas at the model I/O layer only.
- Authorization is scope + permissions + mode—not keyword “cyber filters” as the primary control.

---

## Tool / plugin architecture (future runtime)

- `ToolSpec` (name, JSON Schema, risk class, permissions, timeout)
- Registry loads plugins without rewriting the loop core
- Safe defaults and test fakes first; real terminal/scanner opt-in

---

## Security boundaries (summary)

- Gateway: zero tool execution; treat model output and tool-result text as untrusted data.
- Runtime: must not bypass policy; must isolate tasks/sessions.
- Executor: enforce path/host allow-lists, timeouts, concurrency caps.
- Secrets: not logged; not passed to UAB prompts by default.

---

## Backward compatibility (Phase 1–3)

- `/v1/chat/completions` contract preserved (tools, `tool_choice`, streaming policy, sessions, errors).
- Existing adapters and ManagedBrowserMode remain valid.
- Gateway-only deployments remain supported forever.
- Additive packages must not require gateway users to install the runtime.

---

## Proposed package structure (target)

```text
universal-ai-bridge/
  src/uab/                 # gateway only
  tests/                   # gateway regression gate
  docs/                    # this freeze + compatibility docs
  packages/agent_runtime/  # future — not created in 4.0
  packages/agent_tools_*/  # future plugins
```

Phase 4.0 does **not** create those packages yet.

---

## What must NEVER move into `src/uab`

- Agent planning loop / state machine
- Task store, durable memory, report engine
- Policy FULL_ALLOW/ASK/DENY for **execution**
- Tool executor implementations (terminal, scanner, agent browser, etc.)
- Hardcoded single-vertical “cyber agent” or playbook engine

---

## Testing strategy

| Suite | Role |
|-------|------|
| Existing `tests/` | Permanent gateway regression gate |
| Future runtime tests | Separate path/package; mocked UAB HTTP; fake tools only in CI |

---

## Migration strategy

1. Freeze architecture (this document).  
2. Gateway enhancements (token, ExistingBrowserMode, packaging) stay behind flags/defaults that preserve current behavior.  
3. Runtime introduced as a new package consuming UAB `base_url`.  
4. No rewrite of Phase 1–3 modules for agent features.

See [ROADMAP.md](./ROADMAP.md) for Phase 4.1–4.15 milestones.
