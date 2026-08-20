# UniversalAIBridge (UAB)

**A local, OpenAI-compatible LLM gateway that lets any agent use logged-in web AI sessions — ChatGPT, Gemini, and Grok — plus an autonomous agent runtime and an operator web UI.**

> Drop-in replacement for the LLM backend only. Your agent keeps its own planning, memory, tools, terminal, and filesystem. UAB replaces the model endpoint — nothing else.

---

## Table of Contents

- [What it does](#what-it-does)
- [Architecture](#architecture)
- [Repository layout](#repository-layout)
- [Quick start — Gateway](#quick-start--gateway)
- [Using the OpenAI-compatible API](#using-the-openai-compatible-api)
- [Configuration](#configuration)
- [CLI reference](#cli-reference)
- [Agent runtime](#agent-runtime)
- [Web control plane](#web-control-plane)
- [Security model](#security-model)
- [Testing](#testing)
- [Deployment (Docker)](#deployment-docker)
- [Documentation map](#documentation-map)
- [Roadmap](#roadmap)
- [Known limitations](#known-limitations)
- [License](#license)

---

## What it does

UniversalAIBridge sits between an OpenAI-compatible client and a **browser session** that is already logged in to a web AI product. Instead of paying for or provisioning official provider API keys, the bridge drives the web UI with Playwright and exposes a standard `POST /v1/chat/completions` endpoint.

The repository ships **three layers**:

| Layer | Path | Role |
|-------|------|------|
| **Gateway** | `src/uab/` | OpenAI-compatible HTTP server, Playwright browser modes, ChatGPT / Gemini / Grok adapters, CLI (`uab`) |
| **Agent runtime** | `packages/agent_runtime/` | Durable task orchestration, policy engine, tool executor, plugin system, RBAC platform model, Control API (`/agent/v1`) |
| **Web control plane** | `packages/web/frontend/` | Next.js operator UI — org/project context, tasks, approvals, live events, reports, settings |

Supporting packages: **`uab_plugin_sdk`** (plugin contract), **`agent_tools_stdlib`** (stdlib tool plugins), and **`uab_plugin_external_demo`** (example external plugin).

### Core principles

- **Thin provider** — the gateway never plans, remembers, or executes tools for you; it only translates OpenAI HTTP ↔ web browser UI.
- **Bring your own session** — log in once in the managed browser profile; cookies persist in a local Playwright profile.
- **Pluggable providers** — every web AI backend implements the same `ProviderAdapter` interface.
- **Policy-first runtime** — the runtime authorizes every tool call through `FULL_ALLOW` / `ASK` / `DENY` policy profiles before execution.

---

## Architecture

```mermaid
flowchart TB
    subgraph Clients["Clients & Agents"]
        A["Hermes · OpenHands · Any OpenAI-compatible client"]
    end

    subgraph Gateway["UAB Gateway — src/uab (port 3927)"]
        API["FastAPI<br/>/v1/chat/completions · /v1/models · /health"]
        CORE["ProviderService<br/>SessionManager · SecurityPolicy"]
        BROWSER["BrowserMode<br/>Managed (Playwright) · Existing (CDP)"]
        ADAPTERS["ProviderAdapters<br/>ChatGPT · Gemini · Grok"]
        CLI["CLI — uab start / status / models / session / config"]
        API --> CORE --> BROWSER --> ADAPTERS
    end

    subgraph WebAI["Logged-in web AI sessions"]
        CG["chatgpt.com"]
        GM["gemini.google.com"]
        GX["x.com/i/grok"]
    end

    subgraph Runtime["Agent Runtime — packages/agent_runtime"]
        CONTROL["Control API /agent/v1"]
        LOOP["Autonomous Loop · DurableWorker"]
        POLICY["PolicyEngine<br/>FULL_ALLOW · ASK · DENY"]
        EXEC["ToolExecutor · Runners (in-process / subprocess)"]
        PLUGINS["Plugin system · SDK · certification"]
        PLATFORM["Platform · RBAC · packs · engagements · secrets"]
        STORE["Durable store · checkpoints · audit · reports"]
        CONTROL --> LOOP --> POLICY --> EXEC --> PLUGINS
        PLATFORM --> STORE
    end

    subgraph WebUI["Web Control Plane — packages/web/frontend"]
        UI["Next.js 14 operator UI"]
    end

    A -- "POST /v1/chat/completions" --> API
    ADAPTERS --> CG & GM & GX
    UI -- "HTTP + SSE" --> CONTROL
```

### Request path (gateway)

```mermaid
sequenceDiagram
    participant C as OpenAI client
    participant S as FastAPI server
    participant P as ProviderService
    participant B as BrowserMode
    participant W as Web AI UI

    C->>S: POST /v1/chat/completions (model, messages, stream)
    S->>P: validate request · security gates (length / rate / approval)
    P->>B: get_or_create_session(provider, force_new?)
    B->>W: open / reuse page (Playwright)
    P->>W: send_message / stream_message
    W-->>P: completion text or deltas
    P-->>S: OpenAI-shaped response / SSE chunks
    S-->>C: 200 JSON or text/event-stream
```

---

## Repository layout

```
universal-ai-bridge/
├── src/uab/                      # Gateway (OpenAI-compatible server + CLI)
│   ├── cli.py                    # Click CLI: start, status, models, session, config
│   ├── server.py                 # FastAPI app: /health, /v1/models, /v1/chat/completions
│   ├── core/                     # ProviderService, sessions, security, tool protocol,
│   │                             #   tool loop, error contract, observability, auth
│   ├── browser/                  # BrowserMode ABC, Playwright managed mode, CDP stub
│   ├── adapters/                 # ChatGPT / Gemini / Grok adapters + registry
│   └── models/types.py           # Pydantic request/response types
├── packages/
│   ├── agent_runtime/            # Task engine, policy, executor, runners, plugins,
│   │                             #   platform/RBAC, Control API, durable stores
│   ├── uab_plugin_sdk/           # Plugin SDK (manifest, context, tools, harness)
│   ├── agent_tools_stdlib/       # Stdlib tool plugins (echo, terminal, http)
│   ├── uab_plugin_external_demo/ # Reference external plugin
│   └── web/frontend/             # Next.js operator UI (W1–W7)
├── config/default.yaml           # Gateway configuration
├── docs/                         # Architecture & subsystem documentation (37 docs)
├── tests/                        # Gateway regression tests
├── DOCUMENTATION.md              # Long-form technical documentation (with diagrams)
├── Dockerfile / docker-compose.yml
└── pyproject.toml
```

---

## Quick start — Gateway

**Requirements:** Python ≥ 3.12.

```bash
cd universal-ai-bridge

# 1. Install
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
playwright install chromium

# 2. Start — opens a visible browser so you can log in
uab start

#    No display / SSH / CI? Run headless or under a virtual framebuffer:
#    uab start --headless        or:   xvfb-run -a uab start

# 3. Health check (separate terminal)
uab status
```

> **First run:** log in to ChatGPT / Gemini / Grok in the browser window that opens. Sessions persist in `~/.uab/browser_data` (configurable), so later runs stay logged in — even headless.

Point any OpenAI-compatible client at:

```text
Base URL:  http://127.0.0.1:3927/v1
API key:   any non-empty string (ignored unless UAB_API_TOKEN is set)
Model:     chatgpt · chatgpt-5 · gemini-2.5-pro · grok-3 · …  (see uab models)
```

---

## Using the OpenAI-compatible API

### curl

```bash
curl http://127.0.0.1:3927/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "chatgpt",
    "messages": [{"role": "user", "content": "Say hello"}],
    "stream": false
  }'
```

### OpenAI Python SDK

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:3927/v1", api_key="dummy")

resp = client.chat.completions.create(
    model="chatgpt",
    messages=[{"role": "user", "content": "Hello from UniversalAIBridge"}],
)
print(resp.choices[0].message.content)
```

### Force a new web conversation

```json
{
  "model": "chatgpt",
  "messages": [{"role": "user", "content": "Start fresh"}],
  "force_new_session": true
}
```

### Streaming

Set `"stream": true` — the server responds with standard OpenAI-style SSE (`text/event-stream`) chunks. All major OpenAI client libraries handle this transparently.

### Supported model IDs

| Provider | Model IDs |
|----------|-----------|
| ChatGPT | `chatgpt`, `chatgpt-4o`, `chatgpt-4o-mini`, `chatgpt-o1`, `chatgpt-o1-mini`, `chatgpt-4.1`, `chatgpt-4.1-mini`, `chatgpt-5`, `chatgpt-5-thinking`, `chatgpt-5-pro` |
| Gemini | `gemini`, `gemini-2.5-pro`, `gemini-2.5-flash`, `gemini-2.0-flash`, `gemini-1.5-pro`, `gemini-1.5-flash` |
| Grok | `grok`, `grok-3`, `grok-3-mini`, `grok-2`, `grok-2-mini`, `grok-4`, `grok-4.6` |

---

## Configuration

Configuration lives in `config/default.yaml` and can be overridden per-user at `~/.uab/config.yaml` or via `--config <path>`. Key sections:

```yaml
server:
  host: "127.0.0.1"      # localhost only by default
  port: 3927
  api_token: ""          # optional; UAB_API_TOKEN env var overrides

browser:
  mode: "managed"        # "managed" (Playwright) | "existing" (CDP, opt-in)
  cdp_url: "http://127.0.0.1:9222"
  user_data_dir: "~/.uab/browser_data"
  headless: false        # set true when there is no display
  slow_mo: 50

providers:
  default: "chatgpt"
  chatgpt: { enabled: true, base_url: "https://chatgpt.com" }
  gemini:  { enabled: true, base_url: "https://gemini.google.com/app" }
  grok:    { enabled: true, base_url: "https://x.com/i/grok" }

security:
  approval_mode: "off"   # "off" | "on-new-session" | "always"
  max_message_length: 100000
  rate_limit_per_minute: 20

features:
  tool_translation_enabled: true   # OpenAI tools → web protocol translation

observability:
  enabled: false
  log_tool_names: true
  log_tool_arguments: false
  log_provider_content: false
```

Environment variables: `UAB_CONFIG` (config path), `UAB_API_TOKEN` (gateway API token).

---

## CLI reference

| Command | Description |
|---------|-------------|
| `uab start [--host H] [--port P] [--config PATH] [--headless/--no-headless]` | Start the daemon (browser + HTTP server) |
| `uab status` | Health check + list models from the running server |
| `uab models` | Print available model IDs |
| `uab session list` | Show session policy notes |
| `uab session new [--provider NAME]` | Print example JSON for a fresh conversation |
| `uab config` | Dump the effective configuration |
| `uab version` / `uab --version` | Print version |

---

## Agent runtime

`packages/agent_runtime` provides a durable, policy-governed autonomous execution engine. It is a **library** (not a separate daemon binary) — applications build a Control API app with `create_control_app(...)` from `agent_runtime.api.app`.

```mermaid
flowchart LR
    subgraph API["Control API /agent/v1"]
        T["/tasks · /tasks/{id} · start · pause · resume · cancel"]
        A["/tasks/{id}/approvals"]
        R["/tasks/{id}/report"]
        E["/tasks/{id}/events (SSE)"]
        O["/orgs · /orgs/{id}/projects · /projects/{id}"]
    end

    API --> HUB["RuntimeHub"]
    HUB --> LOOP["Autonomous Loop (DurableWorker)"]
    HUB --> STORE["TaskStore (durable, SQLite-ready)"]
    LOOP --> POLICY["PolicyEngine"]
    POLICY --> EXEC["ToolExecutor"]
    EXEC --> RUN["In-process / subprocess runners"]
    EXEC --> PLUGINS["Plugins (SDK / discovery / certification)"]
    STORE --> CKPT["Checkpoints · Audit · Reports · Memory"]
```

**Capabilities**

| Area | What exists |
|------|-------------|
| Task lifecycle | Create, start, pause, resume, cancel; budgets, scope, metadata |
| Policy engine | `FULL_ALLOW` / `ASK` / `DENY` modes, tool policies, permission scopes |
| Execution | `ToolExecutor` with in-process and subprocess (JSON IPC) runners |
| Plugins | SDK contract, discovery, isolation metadata, certification checks |
| Platform | Orgs → projects, RBAC (principal/role), API-key models, packs, engagements |
| Durability | Task store, checkpoints, audit events, report store, memory provider |
| Brain | `BrainBackend` abstraction + OpenAI-compatible and fallback backends |
| Observability | Audit events, SSE streams, structured reporting |

**Control API highlights** (all under `/agent/v1`):

| Endpoint | Purpose |
|----------|---------|
| `GET /health` | Liveness |
| `POST/GET /tasks`, `GET /tasks/{id}` | Create / list / inspect tasks |
| `POST /tasks/{id}/start \| pause \| resume \| cancel` | Task control |
| `GET /tasks/{id}/approvals`, `POST /tasks/{id}/approvals/{approval_id}` | Approve / deny policy asks |
| `GET /tasks/{id}/report` | Task report |
| `GET /tasks/{id}/events` | SSE event stream |
| `POST/GET /orgs`, `/orgs/{id}/projects`, `GET /projects/{id}` | Platform hierarchy |

Auth: optional Bearer token, independent of the gateway token; non-loopback requests require auth by default (`require_auth_non_loopback=True`).

---

## Web control plane

`packages/web/frontend` is a **Next.js 14 + React 18 + TypeScript + Tailwind** operator UI. It talks **only** to the Control API over HTTP/SSE — it never imports gateway or runtime internals and never executes tools.

```bash
cd packages/web/frontend
cp .env.example .env.local
# NEXT_PUBLIC_CONTROL_API_URL=http://127.0.0.1:8000   # your Control API bind
npm install
npm run dev
```

| Milestone | Status | Scope |
|-----------|--------|-------|
| W1 Shell + org/project context | ✅ Complete | App shell, org→project switcher, nav |
| W2 Project workspace | ✅ Complete | Header, tabs, metric cards, task lists |
| W3 Task workflows | ✅ Complete | Create, list, detail, controls, SSE events, reports |
| W4 Approvals | ✅ Complete | Task-scoped approval panels |
| W5 Settings | ✅ Complete | Token/endpoint settings, connection status |
| W6 Mobile refinement | ✅ Complete | Responsive layouts |
| W7 Performance & accessibility | ✅ Complete | Query hygiene, event caps, a11y |
| W8 Certification | ⏳ Not started | Formal release certification |

Pages: Overview · Tasks · Approvals · Audit · Policies · Projects · Reports · Settings · Tools · Engagements.

See `packages/web/frontend/README.md` and its `docs/` (API, DEVELOPER, SECURITY, USER_GUIDE).

---

## Security model

| Layer | Control |
|-------|---------|
| **Gateway** | Binds to `127.0.0.1` by default; optional API token (`UAB_API_TOKEN`); message length + per-provider rate limits; optional approval gate (`on-new-session` / `always`); never executes local tools |
| **Runtime** | `PolicyEngine` authorizes every tool call; RBAC on the Control API; secrets redacted in logs; runners provide process-boundary isolation (not a full sandbox) |
| **Web** | Presentation only — project context in the UI is *not* authorization; backend RBAC is authoritative; tokens masked in UI |

**Operational guidance**

- Do **not** expose the gateway or Control API on untrusted networks without auth + network controls.
- Web-UI automation may violate provider Terms of Service — use for personal/experimental purposes. Account risk is on the operator.
- Subprocess runners give process isolation + timeouts, **not** container-grade sandboxing. For hostile plugins, use container/VM isolation at the deployment layer.

---

## Testing

```bash
# Gateway suite (from repo root)
pip install -e ".[dev]"
pytest tests/ -q                 # 297 tests

# Runtime suite
cd packages/agent_runtime
# Include the SDK example plugin dir so subprocess-runner tests can import it:
export PYTHONPATH="$PWD/src:../uab_plugin_sdk/src:../uab_plugin_sdk/examples/hello_plugin"
pytest tests/ -q                 # 241 tests

# Plugin SDK & stdlib plugins
cd ../uab_plugin_sdk   && pytest tests/ -q    # 14 tests
cd ../agent_tools_stdlib && pytest tests/ -q  # 9 tests

# Web
cd packages/web/frontend
npm run typecheck && npm run build
```

Adapter unit tests mock the Playwright page — they run without live provider accounts. Live end-to-end runs against real ChatGPT / Gemini / Grok require a manual login and are not part of CI.

---

## Deployment (Docker)

A gateway container is provided (see `Dockerfile` + `docker-compose.yml`):

```bash
docker compose up --build
# Gateway:  http://127.0.0.1:3927/v1   (headless browser)
```

The container installs Playwright Chromium and runs `uab start --headless`. Persist the browser profile (`uab-browser-data` volume) if you log in inside the container.

---

## Documentation map

| Doc | Topic |
|-----|-------|
| [DOCUMENTATION.md](DOCUMENTATION.md) | **Long-form technical documentation with diagrams** (start here) |
| [docs/README.md](docs/README.md) | Index of all subsystem docs |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Gateway vs runtime split |
| [docs/OPENAI_COMPATIBILITY.md](docs/OPENAI_COMPATIBILITY.md) | Chat completions contract |
| [docs/CONTROL_API.md](docs/CONTROL_API.md) | Runtime Control API |
| [docs/POLICY_ENGINE.md](docs/POLICY_ENGINE.md) | Tool authorization |
| [docs/RBAC.md](docs/RBAC.md) · [docs/PLATFORM.md](docs/PLATFORM.md) | Platform tenancy |
| [docs/PLUGIN_SDK.md](docs/PLUGIN_SDK.md) · [docs/PLUGIN_DISCOVERY.md](docs/PLUGIN_DISCOVERY.md) · [docs/PLUGIN_RUNNERS.md](docs/PLUGIN_RUNNERS.md) | Plugin system |
| [docs/DURABLE_RUNTIME.md](docs/DURABLE_RUNTIME.md) · [docs/CHECKPOINT.md](docs/CHECKPOINT.md) | Durability |
| [docs/REPORTING.md](docs/REPORTING.md) · [docs/AUDIT_EVENTS.md](docs/AUDIT_EVENTS.md) | Reporting & audit |
| [docs/WEB_ARCHITECTURE.md](docs/WEB_ARCHITECTURE.md) · [docs/WEB_UI_RUNBOOK.md](docs/WEB_UI_RUNBOOK.md) | Web layer |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Roadmap / status |
| [packages/web/frontend/README.md](packages/web/frontend/README.md) | Web product README |

---

## Roadmap

Implemented: gateway MVP + tool protocol + managed browser + three adapters + optional CDP mode · runtime tasks / policy / executor / plugins / platform / Control API · web W1–W7.

In progress / planned: web W8 certification · fuller Control API surface (packs/members/audit lists) · production web session auth · multi-node operations.

See [docs/ROADMAP.md](docs/ROADMAP.md) for the detailed phase history.

---

## Known limitations

1. **UI fragility** — selectors target web-UI DOM that changes often; fallback chains help but are not self-healing.
2. **Manual login** — no automated OAuth/password flow; you log in once in the managed browser profile.
3. **Streaming quality** — streamed turns are detected by polling visible text; may lag, duplicate, or miss tokens versus official APIs.
4. **ToS / account risk** — automating web UIs may violate provider terms; use at your own risk.
5. **One preferred session per provider** — not a full multi-conversation manager.
6. **CDP mode is opt-in** — attaching to an already-open Chrome (`browser.mode: existing`) is supported but less battle-tested.
7. **No CAPTCHA / bot-detection bypass** beyond light launch flags.
8. **Headless environments** — default headed mode requires a display; use `--headless` or `xvfb-run` (see [Quick start](#quick-start--gateway)).

---

## License

MIT — see package metadata in `pyproject.toml`. Version **0.1.0**, Python **≥ 3.12**.

---

*UniversalAIBridge — thin LLM provider, durable agent runtime, operator web UI.*

