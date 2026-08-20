# UniversalAIBridge — Technical Documentation

**Version:** 0.1.0  
**Language:** Python ≥ 3.12 · TypeScript (Web UI)  
**License:** MIT  
**Repository:** `universal-ai-bridge`

This document describes the **implemented** architecture, modules, behaviour, and operational surface of UniversalAIBridge (UAB), a three-layer platform:

1. **Gateway** (`src/uab`) — OpenAI-compatible LLM endpoint backed by logged-in web AI sessions.
2. **Agent Runtime** (`packages/agent_runtime`) — durable, policy-governed autonomous task engine.
3. **Web Control Plane** (`packages/web/frontend`) — operator UI over the runtime Control API.

Anything designed but not implemented is explicitly marked as such.

---

## Table of Contents

1. [Overview and goals](#1-overview-and-goals)
2. [System architecture](#2-system-architecture)
3. [Repository layout](#3-repository-layout)
4. [Gateway — HTTP surface](#4-gateway--http-surface)
5. [Gateway — request pipeline](#5-gateway--request-pipeline)
6. [Browser modes](#6-browser-modes)
7. [Provider adapters](#7-provider-adapters)
8. [Tool protocol translation](#8-tool-protocol-translation)
9. [Session management](#9-session-management)
10. [Security & approval](#10-security--approval)
11. [Configuration](#11-configuration)
12. [CLI reference](#12-cli-reference)
13. [Agent runtime — architecture](#13-agent-runtime--architecture)
14. [Agent runtime — modules](#14-agent-runtime--modules)
15. [Control API](#15-control-api)
16. [Durability, checkpoints & audit](#16-durability-checkpoints--audit)
17. [Plugin system](#17-plugin-system)
18. [Web control plane](#18-web-control-plane)
19. [Deployment](#19-deployment)
20. [Testing](#20-testing)
21. [Security model & threat notes](#21-security-model--threat-notes)
22. [Known limitations](#22-known-limitations)
23. [Roadmap](#23-roadmap)
24. [Quick reference](#24-quick-reference)

---

## 1. Overview and goals

### 1.1 What UAB is

UniversalAIBridge lets **existing agents** (Hermes, OpenHands, or any OpenAI-compatible client) use **logged-in web AI sessions** — ChatGPT, Gemini, Grok — as their LLM backend, without official provider API keys.

```mermaid
flowchart LR
    A["Local Agent<br/>(planning · memory · tools · terminal)"]
    B["UAB Gateway<br/>OpenAI-compatible HTTP + Playwright"]
    C["Web AI UI<br/>ChatGPT · Gemini · Grok"]
    A <-->|"POST /v1/chat/completions"| B
    B <-->|"browser automation"| C
```

### 1.2 Design choices

| Decision | Rationale |
|----------|-----------|
| **Thin provider (Option A)** | Agents keep planning/memory/tools/terminal/FS; UAB replaces only the LLM endpoint. No agent core is forked or rewritten. |
| **OpenAI-compatible HTTP** | Maximum drop-in compatibility — most agents already support custom base URLs. |
| **BrowserMode abstraction** | Managed (Playwright) mode today; Existing (CDP) mode later — adapters and core stay unchanged. |
| **Playwright persistent context** | Practical login persistence with mature async Python support. |
| **No tool execution in the gateway** | Clear security boundary; agents already own tool systems. |
| **Localhost default** | Reduces the remote abuse surface while the API has no mandatory auth. |
| **Policy-first runtime** | Tool execution in the runtime is always gated by an explicit policy engine. |

### 1.3 Non-goals (by design)

- Rebuild agent frameworks (Hermes, OpenHands, …).
- Own planning, memory, tool execution, terminal, or filesystem handling for the agent.
- Call official provider APIs.
- Provide multi-node tenancy, production SSO/OAuth, or container-grade isolation as a product guarantee.
- Ship Hermes/OpenHands as submodules.

---

## 2. System architecture

```mermaid
flowchart TB
    subgraph L1["Layer 1 — Gateway (src/uab)"]
        direction TB
        API1["FastAPI app<br/>/health · /v1/models · /v1/chat/completions"]
        CORE1["core/ · provider.py · session.py · security.py<br/>tool_loop.py · error_contract.py · observability.py"]
        BR["browser/ · base.py · managed.py · existing.py"]
        AD["adapters/ · base.py · chatgpt.py · gemini.py · grok.py · registry.py"]
        CLI1["cli.py — uab"]
        API1 --> CORE1 --> BR --> AD
    end

    subgraph L2["Layer 2 — Agent Runtime (packages/agent_runtime)"]
        direction TB
        CTRL["api/ · app.py (create_control_app) · auth.py · rate_limit.py · runtime_hub.py"]
        LOOP2["loop/ · agent_loop.py · base.py · states.py · history.py"]
        TASKS["tasks/ · model.py · store.py · ledger.py"]
        POL["policy/ · engine.py · profile.py · scope.py · decision.py"]
        EXEC2["executor/ · executor.py · plugin.py · result.py · validate.py"]
        RUNNERS["runners/ · in_process.py · subprocess_runner.py"]
        PLUG2["plugins/ · discovery.py · sdk_adapter.py"]
        PLAT["platform/ · store.py · rbac.py · models.py · apikeys.py · packs.py · visibility.py"]
        DUR["checkpoint/ · store.py · service.py · model.py"]
        AU["audit/ · events.py · store.py"]
        REP["reports/ · builder.py · models.py · render.py · store.py"]
        MEM["memory/ · provider.py · context.py · redact.py · estimate.py"]
        CTRL --> LOOP2
        CTRL --> PLAT
        LOOP2 --> TASKS
        LOOP2 --> POL
        POL --> EXEC2
        EXEC2 --> RUNNERS
        EXEC2 --> PLUG2
        TASKS --> DUR
        TASKS --> AU
        LOOP2 --> REP
        LOOP2 --> MEM
    end

    subgraph L3["Layer 3 — Web Control Plane (packages/web/frontend)"]
        UI["Next.js 14 · React 18 · TS · Tailwind · TanStack Query"]
    end

    subgraph L4["Plugin ecosystem"]
        SDK["uab_plugin_sdk — manifest · context · tools · harness"]
        STDLIB["agent_tools_stdlib — echo · terminal · http"]
        DEMO["uab_plugin_external_demo"]
    end

    CLI1 --> API1
    UI -- "HTTP / SSE" --> CTRL
    EXEC2 -- "loads / runs" --> SDK
    SDK --> STDLIB
    SDK --> DEMO
```

### 2.1 Data flow — end to end

```mermaid
sequenceDiagram
    autonumber
    participant UI as Web UI
    participant CTRL as Control API (/agent/v1)
    participant HUB as RuntimeHub
    participant WK as DurableWorker / AgentLoop
    participant POL as PolicyEngine
    participant EX as ToolExecutor
    participant GW as Gateway (/v1/chat/completions)
    participant WEB as Web AI (browser)

    UI->>CTRL: POST /tasks {goal, project_id}
    CTRL->>HUB: create task (durable store)
    UI->>CTRL: POST /tasks/{id}/start
    CTRL->>HUB: start → DurableWorker
    HUB->>WK: run loop iteration
    WK->>POL: request tool call decision
    POL-->>WK: ALLOW / ASK / DENY
    WK->>EX: execute allowed tool (in-process or subprocess)
    EX-->>WK: ToolResult
    WK->>GW: model completion (LLM transport)
    GW->>WEB: drive web AI session
    WEB-->>GW: response text
    GW-->>WK: completion
    WK->>HUB: checkpoint + audit event + SSE event
    HUB-->>UI: SSE /tasks/{id}/events
```

---

## 3. Repository layout

```
universal-ai-bridge/
├── pyproject.toml                 # Gateway package metadata, entry point uab
├── README.md                      # Product README
├── DOCUMENTATION.md               # This document
├── config/default.yaml            # Gateway default configuration
├── Dockerfile                     # Gateway container (headless)
├── docker-compose.yml             # Optional gateway deployment
├── MANIFEST.in                    # Package data manifest
├── src/uab/                       # ── Layer 1: Gateway
│   ├── __init__.py                #   __version__ = "0.1.0"
│   ├── cli.py                     #   Click CLI (start/status/models/session/config)
│   ├── server.py                  #   FastAPI OpenAI-compatible server
│   ├── adapters/                  #   Provider adapters + registry
│   ├── browser/                   #   BrowserMode ABC, managed, existing (CDP)
│   ├── core/                      #   provider, session, security, tool_*, auth,
│   │                              #   errors, error_contract, retry_policy,
│   │                              #   observability, capabilities, logging,
│   │                              #   session_ids, tool_choice, tool_models
│   └── models/types.py            #   Pydantic request/response/session types
├── packages/
│   ├── agent_runtime/             # ── Layer 2: Agent Runtime
│   │   ├── pyproject.toml         #   name = "uab-agent-runtime"
│   │   ├── src/agent_runtime/
│   │   │   ├── api/               #   app.py · auth.py · rate_limit.py · runtime_hub.py · schemas.py
│   │   │   ├── audit/             #   events.py · store.py
│   │   │   ├── brain/             #   base.py · fallback.py · openai_compat.py
│   │   │   ├── checkpoint/        #   model.py · service.py · store.py
│   │   │   ├── client/            #   uab_http.py (Brain → gateway client)
│   │   │   ├── concurrency.py
│   │   │   ├── config.py
│   │   │   ├── executor/          #   executor.py · plugin.py · result.py · validate.py
│   │   │   ├── isolation.py       #   IsolationMode (IN_PROCESS / SUBPROCESS)
│   │   │   ├── loop/              #   agent_loop.py · base.py · events.py · history.py · result.py · states.py
│   │   │   ├── memory/            #   provider.py · context.py · redact.py · estimate.py · types.py
│   │   │   ├── platform/          #   store.py · models.py · rbac.py · apikeys.py · packs.py · visibility.py
│   │   │   ├── plugins/           #   discovery.py · sdk_adapter.py · fake.py
│   │   │   ├── policy/            #   engine.py · profile.py · scope.py · decision.py · base.py
│   │   │   ├── reports/           #   builder.py · models.py · render.py · store.py
│   │   │   ├── runners/           #   base.py · in_process.py · subprocess_runner.py
│   │   │   ├── secrets/           #   provider.py · redactor.py
│   │   │   ├── tasks/             #   model.py · store.py · ledger.py
│   │   │   ├── tools/             #   registry.py · spec.py
│   │   │   └── worker.py          #   DurableWorker
│   │   └── tests/                 #   Phase 4/5/6/7 suites (241 tests)
│   ├── uab_plugin_sdk/            # Plugin SDK contract (manifest, context, tools, harness, validation)
│   ├── agent_tools_stdlib/        # Stdlib tool plugins (echo_local, terminal, http_client)
│   ├── uab_plugin_external_demo/  # Reference external plugin
│   └── web/frontend/              # ── Layer 3: Web Control Plane (Next.js)
├── docs/                          # 37 subsystem docs (see docs/README.md)
└── tests/                         # Gateway regression tests (297 tests)
```

---

## 4. Gateway — HTTP surface

**File:** `src/uab/server.py` · FastAPI app.

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/health` | GET | Liveness: `{"status": "ok", "service": "universal-ai-bridge"}` |
| `/v1/models` | GET | All registered model IDs |
| `/v1/chat/completions` | POST | OpenAI-compatible completions (stream + non-stream) |

### 4.1 Request handling

The server accepts full OpenAI request bodies. Known fields are parsed into `ChatCompletionRequest`; unknown fields are stored in `request.extra` and safely ignored. Streaming requests produce OpenAI-style SSE chunks (`text/event-stream`).

Accepted top-level fields: `model`, `messages`, `stream`, `temperature`, `max_tokens`, `max_completion_tokens`, `session_id`, `force_new_session`, `tools`, `tool_choice`, `functions`, `function_call`, `response_format`, `user`, `n`, `stop`, `presence_penalty`, `frequency_penalty`, `logit_bias`, `logprobs`, `top_logprobs`, `top_p`, `seed`, `parallel_tool_calls`, `metadata`.

**UAB extensions:** `session_id`, `force_new_session`.

### 4.2 Error contract

Errors are returned as OpenAI-ish envelopes with structured codes (`INVALID_REQUEST`, `PROVIDER_UNAVAILABLE`, `RATE_LIMITED`, `SECURITY_DENIED`, `TIMEOUT`, `INTERNAL`, …). See `src/uab/core/error_contract.py`.

| Condition | Behaviour |
|-----------|-----------|
| Invalid JSON / request shape | HTTP 400 |
| Not logged in (adapter `detect_errors`) | HTTP 503, message: log in via the managed browser |
| Security deny (length / rate / approval) | HTTP 503 with policy reason |
| Provider service not initialized | HTTP 503 |
| Generation timeout | Adapter logs a warning; may return partial/empty text |
| Page closed externally | Session marked degraded/dead on next use; a new session can be created |

There is **no** automatic re-login, CAPTCHA solving, or multi-tab recovery. Session health is best-effort.

---

## 5. Gateway — request pipeline

### 5.1 Non-streaming path

```mermaid
sequenceDiagram
    participant C as Client
    participant S as Server
    participant P as ProviderService
    participant SP as SecurityPolicy
    participant SM as SessionManager
    participant A as Adapter
    participant B as Browser page

    C->>S: POST /v1/chat/completions
    S->>P: chat_completion(request)
    P->>SP: check length + rate + approval
    SP-->>P: pass / deny
    P->>SM: get_or_create_session(model, force_new)
    SM->>B: reuse healthy page or create new
    P->>A: send_message(page, messages)
    A->>B: type + submit in web UI
    B-->>A: polled response text
    A-->>P: CompletionResult
    P->>P: translate tool protocol if tools present
    P-->>S: OpenAI response
    S-->>C: 200 JSON
```

### 5.2 Streaming path

```mermaid
sequenceDiagram
    participant C as Client
    participant S as Server
    participant P as ProviderService
    participant A as Adapter

    C->>S: POST /v1/chat/completions {stream: true}
    S-->>C: 200 text/event-stream
    loop until generation complete
        P->>A: stream_message(page, messages)
        A-->>P: delta chunk
        P-->>S: OpenAI SSE chunk (choices[0].delta.content)
        S-->>C: data: {…}\n\n
    end
    S-->>C: data: [DONE]
```

Streaming is implemented by polling the visible text of the web UI (`is_generation_complete` / `extract_latest_response`) and diffing deltas.

---

## 6. Browser modes

**Interface:** `src/uab/browser/base.py` — `BrowserMode` (ABC) + `PageHandle`.

| Method | Purpose |
|--------|---------|
| `start()` | Start the backend (launch context / connect) |
| `stop()` | Clean shutdown |
| `is_healthy()` | Liveness check |
| `create_page(url, session_id)` | Open/navigate a page, return `PageHandle` |
| `get_page(session_id)` | Existing handle or `None` |
| `close_page(session_id)` | Close and unregister |
| `list_pages()` | Active session IDs |

### 6.1 Managed mode (default, implemented)

`src/uab/browser/managed.py` — Playwright **persistent context**:

- Launch flags tuned for automation (headless configurable).
- `slow_mo` delay between actions for reliability.
- Profile stored in `browser.user_data_dir` (`~/.uab/browser_data`) — login state survives restarts.
- Default `headless: false` so the operator can log in once; use `--headless` or `xvfb-run` on headless hosts.

### 6.2 Existing mode (CDP, opt-in, implemented)

`src/uab/browser/existing.py` — attaches to an already-running Chrome via `browser.cdp_url` (default `http://127.0.0.1:9222`). Enable with `browser.mode: "existing"`. Less battle-tested than managed mode.

---

## 7. Provider adapters

**Interface:** `src/uab/adapters/base.py` — `ProviderAdapter` (ABC).

| Member | Purpose |
|--------|---------|
| `name` | `"chatgpt"` / `"gemini"` / `"grok"` |
| `supported_models` | List of model ID strings |
| `send_message(page, messages, …)` | Non-streaming completion → `CompletionResult` |
| `stream_message(page, messages, …)` | Async iterator of text deltas |
| `start_new_conversation(page)` | New-chat action or navigate to root |
| `is_generation_complete(page)` | Stop button gone + assistant text present |
| `extract_latest_response(page)` | Last assistant message text |
| `detect_errors(page)` | Login wall / rate limit / transient errors → `ErrorInfo` |
| `is_healthy(page)` | Input present and not on a login wall |

### Adapter registry

`src/uab/adapters/registry.py` — maps provider name / model name → adapter instance; `get_by_model` falls back to treating the model string as a provider name. New providers register here (or via entry points later).

### Supported model IDs

| Provider | Models |
|----------|--------|
| ChatGPT | `chatgpt`, `chatgpt-4o`, `chatgpt-4o-mini`, `chatgpt-o1`, `chatgpt-o1-mini`, `chatgpt-4.1`, `chatgpt-4.1-mini`, `chatgpt-5`, `chatgpt-5-thinking`, `chatgpt-5-pro` |
| Gemini | `gemini`, `gemini-2.5-pro`, `gemini-2.5-flash`, `gemini-2.0-flash`, `gemini-1.5-pro`, `gemini-1.5-flash` |
| Grok | `grok`, `grok-3`, `grok-3-mini`, `grok-2`, `grok-2-mini`, `grok-4`, `grok-4.6` |

Adapters use **selector fallback chains** for the web-UI DOM. Unit tests mock the Playwright page; live runs require a real logged-in session.

---

## 8. Tool protocol translation

**Files:** `src/uab/core/tool_*` (`tool_protocol`, `tool_translate`, `tool_loop`, `tool_results`, `tool_models`, `tool_parse`, `tool_validate`, `tool_choice`).

The gateway **translates** OpenAI-style tool calls into a text protocol for the web UI — it does **not execute** tools.

- `build_protocol_prompt(tools, tool_choice)` — injects a leading system message describing available tools.
- `parse_model_output(...)` — parses the web UI response into structured tool calls (`ToolParseSuccess` / `ToolParseFailure`).
- `associate_tool_results(...)` / `build_tool_results_context(...)` — folds `role: tool` messages back into context, associated strictly with prior `tool_call_id`s.
- `should_parse_retry(...)` — retry policy for parse failures.

Multi-turn assistant tool calls are summarized once (IDs only) to avoid duplication, and raw `role=tool` messages are not double-sent. Enabled via `features.tool_translation_enabled` (default `true`).

---

## 9. Session management

**File:** `src/uab/core/session.py`

| API | Behaviour |
|-----|-----------|
| `get_or_create_session(model, provider, session_id, force_new)` | Resolve adapter; reuse a healthy session for the same provider unless `force_new`; otherwise create a page via the BrowserMode |
| `get_session(id)` | Lookup |
| `list_sessions()` | `SessionInfo` list |
| `close_session(id)` / `close_all()` | Close pages and mark dead |

Sessions are keyed per provider; `force_new_session: true` in the request body (or `uab session new`) starts a fresh web conversation. `session_id` (validated by `core/session_ids.py`) can pin a specific session.

---

## 10. Security & approval

**File:** `src/uab/core/security.py`

```mermaid
flowchart LR
    REQ["Incoming request"] --> L["length check<br/>max_message_length"]
    L --> R["rate limit<br/>sliding 60s / provider"]
    R --> A{"approval_mode?"}
    A -->|off| OK["pass"]
    A -->|on-new-session| A2{"new session?"}
    A2 -->|yes| CB["approval callback"]
    A2 -->|no| OK
    A -->|always| CB
    CB -->|approve| OK
    CB -->|deny| DENY["SECURITY_DENIED → 503"]
```

- `SecurityConfig.approval_mode`: `off` | `on-new-session` | `always`.
- `max_message_length` (default 100 000), `rate_limit_per_minute` (default 20 per provider).
- `approval_callback`: optional async `(reason, request) -> bool`; CLI attaches a `Approve? [y/N]` prompt when `approval_mode != off`.
- If no callback is attached, auto-approve with a warning.

**Auth:** optional API token middleware (`core/auth.py`) enabled by setting `UAB_API_TOKEN` (or `server.api_token`). Localhost binding is the primary network control.

---

## 11. Configuration

**File:** `config/default.yaml` (override: `--config <path>`, `~/.uab/config.yaml`, env `UAB_CONFIG`).

```yaml
server:
  host: "127.0.0.1"
  port: 3927
  api_token: ""                  # optional; UAB_API_TOKEN overrides

browser:
  mode: "managed"                # "managed" | "existing" (CDP)
  cdp_url: "http://127.0.0.1:9222"
  user_data_dir: "~/.uab/browser_data"
  headless: false
  slow_mo: 50

providers:
  default: "chatgpt"
  chatgpt: { enabled: true, base_url: "https://chatgpt.com" }
  gemini:  { enabled: true, base_url: "https://gemini.google.com/app" }
  grok:    { enabled: true, base_url: "https://x.com/i/grok" }

security:
  approval_mode: "off"
  max_message_length: 100000
  rate_limit_per_minute: 20

logging:
  level: "INFO"
  file: "~/.uab/uab.log"

features:
  tool_translation_enabled: true

observability:
  enabled: false
  level: INFO
  log_tool_names: true
  log_tool_arguments: false
  log_provider_content: false
```

---

## 12. CLI reference

Entry point: `uab = uab.cli:main` (`pyproject.toml`).

| Command | Description |
|---------|-------------|
| `uab start [--host] [--port] [--config] [--headless/--no-headless]` | Start ManagedBrowserMode + SessionManager + ProviderService + uvicorn |
| `uab status` | Probe `/health` + `/v1/models` |
| `uab models` | Print model IDs from the running server |
| `uab session list` | Session policy notes (state lives in the daemon) |
| `uab session new [--provider]` | Print example JSON with `force_new_session: true` |
| `uab config` | Dump effective YAML config |
| `uab version` / `--version` | Print version |

Config search order: `--config` path → `config/default.yaml` → package-relative default → `~/.uab/config.yaml`.

---

## 13. Agent runtime — architecture

`packages/agent_runtime` is a **library** exposing a Control API factory (`create_control_app`) plus composable subsystems. There is no standalone daemon binary.

```mermaid
flowchart TB
    APP["create_control_app(hub, platform_store, rbac_engine, api_key_store, …)"]
    APP --> AUTH["ControlAuth (Bearer token · principal map · API keys)"]
    APP --> RL["RateLimiter"]
    APP --> HUB["RuntimeHub"]
    HUB --> TS["TaskStore (durable)"]
    HUB --> WK["DurableWorker"]
    WK --> LOOP["AgentLoop"]
    LOOP --> BRAIN["BrainBackend (OpenAI-compat / fallback)"]
    LOOP --> POL["PolicyEngine"]
    POL --> EX["ToolExecutor"]
    EX --> IP["InProcessRunner"]
    EX --> SP["SubprocessRunner (JSON IPC)"]
    EX --> DISCO["PluginLoader / Discovery"]
    TS --> CKPT["CheckpointStore"]
    TS --> AUD["AuditStore"]
    HUB --> REP["ReportStore / ReportBuilder"]
    HUB --> MEM["MemoryProvider"]
```

### Isolation

`isolation.py` defines `IsolationMode` (`IN_PROCESS` / `SUBPROCESS`). The subprocess runner executes a worker with versioned JSON IPC over stdin/stdout, a response-size cap (512 KB), and a timeout. This is **process isolation, not a sandbox**.

---

## 14. Agent runtime — modules

| Module | Responsibility |
|--------|----------------|
| `tasks/` | Task model (status machine, budgets, scope, metadata), durable `TaskStore` (SQLite-ready, `InMemoryTaskStore` default), `ledger.py` accounting |
| `loop/` | `AgentLoop` — autonomous iterations: history, state machine (`IDLE/RUNNING/…`), events, results |
| `worker.py` | `DurableWorker` — leases task from the store, drives the loop, persists checkpoints |
| `policy/` | `PolicyEngine` + `PolicyProfile` (mode `FULL_ALLOW`/`ASK`/`DENY`), tool policy, permission scopes, decision objects |
| `executor/` | `ToolExecutor` — validates, binds plugins, enforces policy, returns `ToolResult` |
| `runners/` | `InProcessRunner`, `SubprocessRunner` (JSON IPC worker), `get_runner()` |
| `plugins/` | `PluginLoader`/discovery, SDK adapter (`sdk_adapter.py`), fake plugins for tests |
| `platform/` | Orgs → projects, RBAC (roles/permissions), API-key store + service identities, policy packs, engagements, visibility |
| `checkpoint/` | Checkpoint model/service/store — task resume |
| `audit/` | Typed audit events + store |
| `reports/` | Report builder, models, JSON/Markdown renderers, store |
| `memory/` | Memory provider, context builder, redaction, estimation |
| `secrets/` | Secret provider interface + redactor (never logs secrets) |
| `brain/` | `BrainBackend` abstraction; `openai_compat` (calls the UAB gateway via `client/uab_http.py`); `fallback` chain |
| `api/` | `create_control_app`, `ControlAuth`, `RateLimiter`, `RuntimeHub`, Pydantic schemas |
| `tools/` | `ToolRegistry` + `ToolSpec` (input schemas) |
| `config.py` / `concurrency.py` | Shared config and concurrency utilities |

---

## 15. Control API

**File:** `packages/agent_runtime/src/agent_runtime/api/app.py` — base path `/agent/v1`.

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/agent/v1/health` | GET | Liveness |
| `/agent/v1/tasks` | POST / GET | Create / list tasks |
| `/agent/v1/tasks/{task_id}` | GET | Task detail |
| `/agent/v1/tasks/{task_id}/start` | POST | Start task |
| `/agent/v1/tasks/{task_id}/pause` | POST | Pause task |
| `/agent/v1/tasks/{task_id}/resume` | POST | Resume task |
| `/agent/v1/tasks/{task_id}/cancel` | POST | Cancel task |
| `/agent/v1/tasks/{task_id}/approvals` | GET | Open approvals |
| `/agent/v1/tasks/{task_id}/approvals/{approval_id}` | POST | Approve / deny |
| `/agent/v1/tasks/{task_id}/report` | GET | Task report |
| `/agent/v1/tasks/{task_id}/events` | GET | SSE event stream |
| `/agent/v1/orgs` | POST / GET | Create / list orgs |
| `/agent/v1/orgs/{org_id}` | GET | Org detail |
| `/agent/v1/orgs/{org_id}/projects` | POST / GET | Create / list projects |
| `/agent/v1/projects/{project_id}` | GET | Project detail (RBAC `project:read`) |

**Auth defaults:** `require_auth_non_loopback=True` — non-loopback requests must present a Bearer token (or valid API key); loopback may skip auth when no token configured. RBAC checks (`_require(request, permission, org_id, project_id)`) gate platform reads.

> **Note:** some platform list routes (members, packs, engagements, audit lists) exist in models/stores and are consumed by the Web UI client, but are not all exposed as HTTP routes yet — see the Web API client (`packages/web/frontend/src/lib/api/client.ts`) for the current contract.

---

## 16. Durability, checkpoints & audit

```mermaid
flowchart LR
    T["Task (durable)"] -->|"lease"| W["DurableWorker"]
    W -->|"iteration"| L["AgentLoop"]
    L -->|"save"| C["CheckpointStore"]
    L -->|"event"| A["AuditStore"]
    L -->|"result"| R["ReportStore"]
    W -->|"state on crash"| T2["TaskStore re-lease → resume from checkpoint"]
```

- **TaskStore** — authoritative task state; `InMemoryTaskStore` default, SQLite-backed store for production. `RuntimeHub` holds only transient handles; after restart the store is the source of truth.
- **Checkpoints** — snapshot loop state so tasks can be paused/resumed/cancelled and survive process restart.
- **Audit events** — typed event log (`audit/events.py`) covering task lifecycle, tool calls, policy decisions; streamed to clients over SSE.
- **Reports** — builder + JSON/Markdown renderers; per-task report endpoint.
- **Memory** — bounded context provider with redaction and token estimation.

---

## 17. Plugin system

```mermaid
flowchart LR
    PLUGIN["uab_plugin_sdk plugin<br/>manifest.py · plugin.py · tool.py · context.py"]
    DISCOVERY["PluginLoader (plugins/discovery.py)<br/>scan entry points / paths"]
    ADAPTER["SDK adapter (plugins/sdk_adapter.py)<br/>manifest → ToolSpec → ToolPlugin"]
    REG["ToolRegistry"]
    EXEC["ToolExecutor"]
    PLUGIN --> DISCOVERY --> ADAPTER --> REG --> EXEC
```

| Package | Contents |
|---------|----------|
| `uab_plugin_sdk` | Manifest, plugin base class, tool decorators, execution context, validation, harness, versioning |
| `agent_tools_stdlib` | Stdlib plugins: `echo_local`, `terminal`, `http_client` |
| `uab_plugin_external_demo` | Reference external plugin implementing the SDK contract |

Plugin execution runs through the **policy engine** — a plugin never runs without an explicit policy decision. Runners isolate plugins in-process or subprocess (see [§13](#13-agent-runtime--architecture)).

---

## 18. Web control plane

**Stack:** Next.js 14 · React 18 · TypeScript 5 · Tailwind 3 · TanStack Query 5 · Zod.

**Boundary:** the UI talks to the Control API over HTTP/SSE only. It never imports gateway/runtime internals and never executes tools. Project context in the UI is presentation, not authorization.

### Pages

| Route | Purpose |
|-------|---------|
| `/` | Overview — health, task counts by status, org context |
| `/tasks` | Task list, create form, status filters |
| `/tasks/[id]` (via detail components) | Detail, controls, approvals, SSE timeline, report |
| `/approvals` | Guidance + link into task-scoped approvals |
| `/audit` | Audit event feed (project-scoped) |
| `/policies` | Policy packs per org |
| `/projects` | Project switcher + metrics |
| `/reports` | Report guidance (per-task reports) |
| `/settings` | Token/endpoint config, connection status |
| `/tools` | Tool packs per org |
| `/engagements` | Engagements per project |

### Milestones

| Milestone | Status |
|-----------|--------|
| W1 Shell + org/project context | ✅ |
| W2 Project workspace | ✅ |
| W3 Task create/detail/controls/SSE/report | ✅ |
| W4 Approvals UI | ✅ |
| W5 Settings / connection status | ✅ |
| W6 Mobile refinement | ✅ |
| W7 Performance / accessibility | ✅ |
| W8 Certification | ⏳ Not started |

Runbook: see `packages/web/frontend/README.md` and `packages/web/frontend/docs/`.

---

## 19. Deployment

### 19.1 Local (recommended)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
playwright install chromium
uab start                 # visible browser → log in once
```

### 19.2 Headless / no display

```bash
uab start --headless          # requires a previously saved profile
# or
xvfb-run -a uab start         # virtual framebuffer
```

### 19.3 Docker (gateway)

```bash
docker compose up --build     # headless browser, port 3927
```

`Dockerfile` installs Chromium deps, copies `src/`, `config/`, installs the package, runs `uab start --headless`. Persist the profile with the `uab-browser-data` volume.

### 19.4 Runtime + Web UI

```python
# Build a Control API app from the runtime library
from agent_runtime.api.app import create_control_app
from agent_runtime.api.runtime_hub import RuntimeHub
# … construct hub, then:
app = create_control_app(hub, api_token=os.environ.get("UAB_RUNTIME_TOKEN"))
```

```bash
cd packages/web/frontend
cp .env.example .env.local    # NEXT_PUBLIC_CONTROL_API_URL=http://127.0.0.1:8000
npm install && npm run dev
```

---

## 20. Testing

| Suite | Command | Count |
|-------|---------|-------|
| Gateway | `pytest tests/ -q` (repo root) | 297 |
| Runtime | `cd packages/agent_runtime && pytest tests/ -q` | 241 |
| Plugin SDK | `cd packages/uab_plugin_sdk && pytest tests/ -q` | 14 |
| Stdlib plugins | `cd packages/agent_tools_stdlib && pytest tests/ -q` | 9 |
| Web | `cd packages/web/frontend && npm run typecheck && npm run build` | — |

**Runtime PYTHONPATH note:** subprocess-runner tests import the SDK example plugin. In a clean environment, set:

```bash
export PYTHONPATH="$PWD/src:../uab_plugin_sdk/src:../uab_plugin_sdk/examples/hello_plugin"
```

**Environment note:** the gateway suite requires `pytest-asyncio` (declared in `[dev]` extras). Without it, async tests fail with “async def functions are not natively supported” — install with `pip install -e ".[dev]"`.

Adapter tests mock Playwright pages and need no provider accounts. Managed-browser tests launch real headless Chromium against `example.com`. Live E2E against ChatGPT/Gemini/Grok requires manual login and is excluded from CI.

---

## 21. Security model & threat notes

| Layer | Controls |
|-------|----------|
| Gateway | Localhost bind · optional `UAB_API_TOKEN` · length/rate limits · approval gate · no tool execution · logging redaction of tool arguments/provider content (configurable) |
| Runtime | PolicyEngine before every tool call · RBAC on Control API · Bearer token + API-key models · non-loopback auth required by default · secrets redacted in logs · subprocess isolation with size/time limits |
| Web | Presentation only · tokens masked · backend RBAC authoritative · CORS configurable |

### Threat notes

- **Web-UI ToS risk:** browser automation of provider web UIs may violate terms; account risk is on the operator.
- **Isolation:** subprocess runners are *not* a sandbox. Do not run hostile plugins without container/VM isolation.
- **No CAPTCHA bypass:** only light launch flags are used.
- **Network exposure:** do not expose the gateway or Control API on untrusted networks without auth and network controls.

---

## 22. Known limitations

1. **UI fragility** — web-UI selectors break when providers change their DOM; fallback chains help but are not self-healing.
2. **Manual login** — no automated OAuth/password flow; log in once in the managed browser profile.
3. **Streaming quality** — polling-based delta detection can lag, duplicate, or miss tokens.
4. **One preferred session per provider** — not a full multi-conversation manager.
5. **No CAPTCHA / bot-detection bypass** beyond light launch flags.
6. **Conversation IDs** — web UIs rarely expose stable IDs; `conversation_id` is often unset.
7. **Platform support** — validated on desktop Linux-class environments with Playwright Chromium.
8. **Headed mode needs a display** — `TargetClosedError` / “Missing X server or `$DISPLAY`” on SSH-only or headless hosts; use `--headless` or `xvfb-run`.
9. **Runtime Control API surface** — some platform list routes (members/packs/engagements/audit lists) are not fully exposed over HTTP.
10. **Web W8** — certification milestone not started.

---

## 23. Roadmap

```mermaid
gantt
    title UniversalAIBridge roadmap (status)
    dateFormat  YYYY-MM-DD
    section Gateway
    MVP gateway + 3 adapters        :done, g1, 2026-01-01, 30d
    Tool protocol translation       :done, g2, 2026-02-01, 30d
    Sessions + error contract       :done, g3, 2026-03-01, 30d
    API token + CDP mode            :done, g4, 2026-04-01, 30d
    section Runtime
    Tasks/policy/executor           :done, r1, 2026-05-01, 30d
    Durable store + checkpoints     :done, r2, 2026-06-01, 30d
    Plugins + runners               :done, r3, 2026-07-01, 30d
    Platform + RBAC                 :done, r4, 2026-08-01, 30d
    section Web
    W1–W7 operator UI               :done, w1, 2026-05-01, 60d
    W8 certification                :w8, 2026-09-01, 30d
```

Detailed phase history: `docs/ROADMAP.md`.

---

## 24. Quick reference

```bash
# Gateway
pip install -e ".[dev]" && playwright install chromium
uab start                    # log in to web UIs in the opened browser
uab status && uab models

# Client
export OPENAI_BASE_URL=http://127.0.0.1:3927/v1
export OPENAI_API_KEY=dummy
# model = chatgpt | chatgpt-5 | gemini-2.5-pro | grok-3 | …

# Runtime (library)
#   create_control_app(hub, ...)  →  uvicorn on /agent/v1

# Web
cd packages/web/frontend && cp .env.example .env.local && npm install && npm run dev
```

---

*End of DOCUMENTATION.md — reflects UniversalAIBridge 0.1.0 as implemented in the repository (gateway, agent runtime, plugin ecosystem, web control plane).*

