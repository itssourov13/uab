# UniversalAIBridge — Technical Documentation

**Version:** 0.1.0 (MVP)  
**Language:** Python ≥ 3.12  
**License:** MIT  

This document describes the **actually implemented** architecture, modules, and behaviour of UniversalAIBridge. Features that are designed but not implemented are explicitly marked as such.

---

## 1. Project purpose and original concept

### 1.1 Goal

UniversalAIBridge is a **local CLI-based LLM provider** that lets existing open-source autonomous agents (e.g. Hermes, OpenHands) talk to **logged-in web AI sessions** (ChatGPT, Gemini, Grok) instead of calling official APIs.

Intended flow:

```
Terminal / Local Agent  ↔  UniversalAIBridge  ↔  Web-based AI (browser)
```

Continuous bidirectional loop:

```
Local Agent → Bridge → AI web UI → Bridge → Local Agent → …
```

### 1.2 Non-goals (by design)

- **Do not rebuild** agent frameworks (Hermes, OpenHands, etc.).
- **Do not** own planning, memory, tool execution, terminal, or filesystem handling.
- **Do not** call official provider APIs.
- Agents change **only** their LLM provider/backend configuration (base URL + model name).

### 1.3 Design choice: Option A — Thin Provider

The project deliberately implements **Option A (Thin Provider)**, not a full agent platform:

| Responsibility              | Owner        |
|----------------------------|--------------|
| Planning / autonomous loop | Agent        |
| Memory / context store     | Agent        |
| Tool registry & execution  | Agent        |
| Terminal / FS / Git        | Agent        |
| LLM request/response       | **Bridge**   |
| Web session / browser      | **Bridge**   |
| Message inject & extract   | **Bridge**   |
| Session routing            | **Bridge**   |
| Security gates on sends    | **Bridge**   |

---

## 2. Core architecture (Option A — Thin Provider)

```
┌─────────────────────────────────────────────────────────┐
│  Existing Agents (Hermes / OpenHands / others)          │
│  - Own planning, memory, tools, terminal, FS, loop      │
└───────────────────────┬─────────────────────────────────┘
                        │  OpenAI-compatible HTTP
                        │  POST /v1/chat/completions
                        ▼
┌─────────────────────────────────────────────────────────┐
│              UniversalAIBridge Core                      │
│  • Provider Interface (ProviderService)                  │
│  • Session Manager                                       │
│  • Security Policy + Approval System                     │
│  • Minimal Logging                                       │
│                                                          │
│  BrowserMode (abstract interface)                        │
│       ├── ManagedBrowserMode   ← implemented (MVP)       │
│       └── ExistingBrowserMode  ← stub only (future)      │
└───────────────────────┬─────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────┐
│           ProviderAdapter layer                          │
│  • ChatGPTAdapter   (implemented)                        │
│  • GeminiAdapter    (implemented)                        │
│  • GrokAdapter      (implemented)                        │
│  • AdapterRegistry                                       │
└───────────────────────┬─────────────────────────────────┘
                        │
                        ▼
          Playwright persistent browser context
          (ChatGPT / Gemini / Grok web UIs)
```

---

## 3. Complete component / module structure

```
universal-ai-bridge/
├── pyproject.toml
├── README.md
├── DOCUMENTATION.md          ← this file
├── config/
│   └── default.yaml
├── src/uab/
│   ├── __init__.py           # __version__ = "0.1.0"
│   ├── cli.py                # Click CLI (start, status, models, session, config)
│   ├── server.py             # FastAPI OpenAI-compatible HTTP server
│   ├── models/
│   │   └── types.py          # Pydantic request/response/session types
│   ├── core/
│   │   ├── logging.py        # setup_logging / get_logger
│   │   ├── session.py        # Session + SessionManager
│   │   ├── provider.py       # ProviderService (chat_completion)
│   │   └── security.py       # SecurityPolicy + ApprovalMode
│   ├── browser/
│   │   ├── base.py           # BrowserMode ABC + PageHandle
│   │   ├── managed.py        # ManagedBrowserMode (Playwright)
│   │   └── existing.py       # ExistingBrowserMode stub (raises NotImplementedError)
│   └── adapters/
│       ├── base.py           # ProviderAdapter ABC
│       ├── chatgpt.py        # ChatGPTAdapter
│       ├── gemini.py         # GeminiAdapter
│       ├── grok.py           # GrokAdapter
│       └── registry.py       # AdapterRegistry + module singleton
└── tests/
    ├── test_step1_skeleton.py
    ├── test_step2_managed_browser.py
    ├── test_step3_chatgpt_adapter.py
    ├── test_step4_gemini_adapter.py
    ├── test_step5_grok_adapter.py
    ├── test_step6_session_provider.py
    ├── test_step7_server.py
    ├── test_step8_cli.py
    ├── test_step9_security.py
    └── test_step10_hardening.py
```

---

## 4. BrowserMode architecture

### 4.1 Purpose

All browser interaction goes through the abstract `BrowserMode` interface (`src/uab/browser/base.py`).  
Adapters never import Playwright directly at module level for control flow; they receive opaque `PageHandle` objects and use `page.raw` only when they need the underlying page API.

### 4.2 PageHandle

```text
PageHandle
  session_id: str
  raw: Any          # Playwright Page (or future CDP handle)
```

### 4.3 BrowserMode interface (implemented methods)

| Method | Description |
|--------|-------------|
| `start()` | Start backend (launch context / connect) |
| `stop()` | Clean shutdown |
| `is_healthy()` | Liveness check |
| `create_page(url, session_id)` | Open/navigate page, return `PageHandle` |
| `get_page(session_id)` | Existing handle or `None` |
| `close_page(session_id)` | Close and unregister |
| `list_pages()` | Active session IDs |

This interface is the extension point for **Existing Browser Mode**.

---

## 5. Managed Browser Mode (implemented)

**File:** `src/uab/browser/managed.py`  
**Class:** `ManagedBrowserMode(BrowserMode)`

### Behaviour

- Uses Playwright **async** API: `async_playwright()` + `chromium.launch_persistent_context(...)`.
- Persistent `user_data_dir` so login cookies/local storage survive restarts.
- Configurable `headless`, `slow_mo`, `viewport`.
- Anti-automation flags: `--disable-blink-features=AutomationControlled`, ignores `--enable-automation`.
- Tracks pages in an internal `session_id → Page` map with an asyncio lock.
- Handles externally closed pages via Playwright `close` callbacks.
- Idempotent `start()` / `stop()`.

### MVP constraint

Only **Managed Browser Mode** is implemented and used by the CLI (`uab start`).

---

## 6. Future Existing Browser Mode (not implemented)

**File:** `src/uab/browser/existing.py`  
**Class:** `ExistingBrowserMode(BrowserMode)`

- Present as a **stub only**.
- Instantiation raises `NotImplementedError` with a message directing users to Managed mode.
- Intended future design (not coded):
  - Attach to an already-running Chrome/Edge via CDP, and/or
  - Browser extension + local messaging.
- Because all control goes through `BrowserMode`, adding this later should not require changes to Core, Session Manager, Adapters, or the Provider Interface.

Config already has `browser.mode: "managed" | "existing"`; only `"managed"` works in the MVP.

---

## 7. ChatGPT, Gemini, and Grok adapters

### 7.1 Common interface — ProviderAdapter

**File:** `src/uab/adapters/base.py`

Required methods:

| Method | Role |
|--------|------|
| `name` | `"chatgpt"` / `"gemini"` / `"grok"` |
| `supported_models` | List of model id strings |
| `send_message(page, messages, …)` | Non-streaming completion → `CompletionResult` |
| `stream_message(page, messages, …)` | Async iterator of text deltas |
| `start_new_conversation(page)` | New chat UI action or navigate to root |
| `is_generation_complete(page)` | Stop-button gone + assistant text present |
| `extract_latest_response(page)` | Last assistant message text |
| `detect_errors(page)` | Login wall, rate limit, transient errors → `ErrorInfo` |
| `is_healthy(page)` | Input present and not on login wall |

### 7.2 ChatGPTAdapter

**File:** `src/uab/adapters/chatgpt.py`  
**Base URL:** `https://chatgpt.com`

- Selector fallback chains for input, send, stop, assistant messages, new chat, login.
- Streaming via polling last assistant text and yielding suffixes.
- Turn completion: Stop button visibility + assistant text heuristics.
- Supported model ids include: `chatgpt`, `chatgpt-4o`, `chatgpt-o1`, `chatgpt-5`, `chatgpt-5-thinking`, `chatgpt-5-pro`, etc.

### 7.3 GeminiAdapter

**File:** `src/uab/adapters/gemini.py`  
**Base URL:** `https://gemini.google.com/app`

- Same interface and flow as ChatGPT.
- Gemini-oriented selectors (`contenteditable` / prompt aria-labels, `model-response`, etc.).
- Models: `gemini`, `gemini-2.5-pro`, `gemini-2.5-flash`, `gemini-1.5-pro`, …

### 7.4 GrokAdapter

**File:** `src/uab/adapters/grok.py`  
**Base URL:** `https://x.com/i/grok`

- Selectors include `[data-testid='grokInput']`, `[data-testid='grokSend']`, `[data-testid='grok-response']`, plus fallbacks.
- Models: `grok`, `grok-3`, `grok-3-mini`, `grok-4`, `grok-4.6`, …

### 7.5 AdapterRegistry

**File:** `src/uab/adapters/registry.py`

- Registers the three adapters at import time.
- `get_by_provider(name)`, `get_by_model(model)`, `list_providers()`, `list_models()`.
- Unknown models fall back to treating the string as a provider name, then to the SessionManager default provider.

---

## 8. Provider interface and OpenAI-compatible API

### 8.1 ProviderService

**File:** `src/uab/core/provider.py`

- Entry point for both HTTP and tests.
- `chat_completion(request, session_id=None, force_new_session=False)`:
  - Runs security checks + approval.
  - Resolves/creates session.
  - Non-stream: `adapter.send_message` → `ChatCompletionResponse`.
  - Stream: yields `ChatCompletionChunk` (role chunk, content deltas, final `finish_reason=stop`).
- Holds the session lock for the duration of a turn (serialized access to the same page).

### 8.2 HTTP server (FastAPI)

**File:** `src/uab/server.py`

| Endpoint | Behaviour |
|----------|-----------|
| `GET /health` | `{"status": "ok", "service": "universal-ai-bridge"}` |
| `GET /v1/models` | Lists all registered model ids |
| `POST /v1/chat/completions` | OpenAI-compatible; supports `stream: true/false` |

**Request body (standard + extensions):**

- Standard: `model`, `messages`, `stream`, `temperature`, `max_tokens`
- Extensions (optional): `session_id`, `force_new_session`

**Streaming:** Server-Sent Events (`text/event-stream`), each chunk as `data: {json}\n\n`, terminated by `data: [DONE]\n\n`.

**Binding:** Config default `127.0.0.1:3927` (localhost only).

### 8.3 Shared types

**File:** `src/uab/models/types.py`

Pydantic models aligned with OpenAI shapes: `ChatMessage`, `ChatCompletionRequest`, `ChatCompletionResponse`, `ChatCompletionChunk`, `CompletionResult`, `SessionInfo`, `ErrorInfo`, `SessionStatus`, etc.

---

## 9. Session Manager

**File:** `src/uab/core/session.py`

### Session

Runtime object: `id`, `provider`, `adapter`, `page` (PageHandle), `model`, `conversation_id`, `status`, timestamps, per-session `asyncio.Lock`.

### SessionManager

| Method | Behaviour |
|--------|-----------|
| `get_or_create_session(model, provider, session_id, force_new)` | Resolve adapter; reuse healthy session for same provider unless `force_new`; else create page via BrowserMode |
| `get_session(id)` | Lookup |
| `list_sessions()` | List `SessionInfo` |
| `close_session(id)` / `close_all()` | Close pages and mark dead |

**Reuse policy (MVP):** One active session is preferred per provider. Explicit `session_id` or `force_new_session` overrides.

Provider base URLs used on create:

- chatgpt → `https://chatgpt.com`
- gemini → `https://gemini.google.com/app`
- grok → `https://x.com/i/grok`

---

## 10. Request / response flow (non-streaming)

1. Agent `POST /v1/chat/completions` with `messages` + `model`.
2. Server builds `ChatCompletionRequest`.
3. `ProviderService._prepare_session`:
   - Resolve adapter from model.
   - `SecurityPolicy.check_request` (length, rate limit, approval need).
   - `approve_if_needed` if required.
   - `SessionManager.get_or_create_session`.
4. Under session lock:
   - `adapter.detect_errors` (e.g. not logged in → 503).
   - `adapter.send_message` (type into UI, wait for completion, extract text).
5. Return OpenAI-style `ChatCompletionResponse`.

---

## 11. Streaming flow

1. Same preparation as non-streaming.
2. Yield initial chunk with `delta.role = "assistant"`.
3. `async for delta in adapter.stream_message(...)`:
   - Adapter polls DOM for growing assistant text and yields suffixes.
4. Yield final chunk with `finish_reason: "stop"`.
5. HTTP layer wraps chunks as SSE.

Streaming reliability depends on provider-specific Stop-button and message selectors; timeouts and fallbacks exist but UI changes can still break detection.

---

## 12. CLI architecture and commands

**File:** `src/uab/cli.py` (Click + Rich)

| Command | Description |
|---------|-------------|
| `uab start [--host] [--port] [--config] [--headless/--no-headless]` | Start ManagedBrowserMode + SessionManager + ProviderService + uvicorn |
| `uab status` | Probe `/health` and `/v1/models` on configured host/port |
| `uab models` | Print model ids from running server |
| `uab session list` | Informational (session state lives in the daemon) |
| `uab session new [--provider]` | Print example JSON with `force_new_session: true` |
| `uab config` | Dump effective YAML config |
| `uab version` / `--version` | Print version |

Config search order: `--config` path → `config/default.yaml` → package-relative default → `~/.uab/config.yaml`.

On `start`, security settings from config are applied; if `approval_mode != off`, the CLI stdin approval callback is attached.

---

## 13. Security and Approval system

**File:** `src/uab/core/security.py`

### SecurityConfig

- `approval_mode`: `off` | `on-new-session` | `always`
- `max_message_length` (default 100_000)
- `rate_limit_per_minute` (default 20, per provider)
- `approval_callback`: optional async `(reason, request) -> bool`

### SecurityPolicy

1. **Length check** — total message content size.
2. **Rate limit** — sliding 60s window per provider name.
3. **Approval** — if mode requires it, call callback (or auto-approve with warning if no callback).
4. `record_request` / `mark_session_approved` after successful gates.

`cli_approval_callback` prompts `Approve? [y/N]` on the daemon terminal.

**Not implemented:** network auth tokens for the HTTP API, multi-user ACL, encrypted session stores. Localhost binding is the primary network control.

---

## 14. Configuration

**File:** `config/default.yaml`

```yaml
server:
  host: "127.0.0.1"
  port: 3927

browser:
  mode: "managed"          # "existing" not implemented
  user_data_dir: "~/.uab/browser_data"
  headless: false
  slow_mo: 50

providers:
  default: "chatgpt"
  chatgpt / gemini / grok: enabled + base_url (informational in MVP)

security:
  approval_mode: "off"
  max_message_length: 100000
  rate_limit_per_minute: 20

logging:
  level: "INFO"
  file: "~/.uab/uab.log"
```

---

## 15. Error handling and recovery

| Condition | Behaviour |
|-----------|-----------|
| Not logged in (adapter `detect_errors`) | `RuntimeError` → HTTP 503 with message to log in via managed browser |
| Security deny (length / rate / approval) | `RuntimeError` → HTTP 503 with policy reason |
| Invalid JSON / request shape | HTTP 400 |
| Provider service not initialized | HTTP 503 |
| Generation timeout | Adapter logs warning; may return partial/empty text |
| Page closed externally | SessionManager marks session degraded/dead on next use; new session can be created |
| Browser stop | All pages closed; context and Playwright stopped |

There is **no** automatic re-login, CAPTCHA solving, or multi-tab recovery beyond creating a new page. Session health is best-effort.

---

## 16. Testing architecture

Tests live under `tests/` and map to implementation steps:

| Test file | Focus |
|-----------|--------|
| `test_step1_skeleton.py` | Imports, ABCs, registry, types |
| `test_step2_managed_browser.py` | Playwright persistent context (headless) |
| `test_step3_chatgpt_adapter.py` | ChatGPTAdapter with mocked Page |
| `test_step4_gemini_adapter.py` | GeminiAdapter mocked |
| `test_step5_grok_adapter.py` | GrokAdapter mocked |
| `test_step6_session_provider.py` | SessionManager + ProviderService |
| `test_step7_server.py` | FastAPI TestClient endpoints |
| `test_step8_cli.py` | Click CLI (httpx mocked where needed) |
| `test_step9_security.py` | Policy, rate limit, approval |
| `test_step10_hardening.py` | README/config/registry smoke |

Adapter tests **do not** require a live logged-in web session; they mock Playwright page locators.  
Managed browser tests launch real headless Chromium against `example.com`.

Run: `pytest` (from project root with `pip install -e ".[dev]"` and `playwright install chromium`).

---

## 17. Android + Termux + Kali/proot compatibility

**Status: not fully validated.** The MVP targets a normal Linux desktop (or similar) with Python 3.12+, Playwright Chromium, and ideally a graphical display.

No Termux-specific builds, proot paths, Android browser bridging, or Kali packaging are present in the codebase.

Agents on Kali can still use the Bridge over localhost HTTP if the Bridge process runs on the same machine (or a reachable host) and the browser can start.

### 17.1 Common issue: `TargetClosedError` / Missing X server / `$DISPLAY`

**Symptom** when running `uab start` (default `headless=False`):

```text
playwright._impl._errors.TargetClosedError: BrowserType.launch_persistent_context:
  Target page, context or browser has been closed

Looks like you launched a headed browser without having a XServer running.
Set either 'headless: true' or use 'xvfb-run <your-playwright-app>' ...

Missing X server or $DISPLAY
The platform failed to initialize. Exiting.
```

**Cause:** Managed Browser Mode opens a **headed** Chromium window by default so you can log in to ChatGPT / Gemini / Grok. Environments without a GUI (SSH-only Kali, many containers, Termux/proot, no `$DISPLAY`) cannot start headed Chromium, so the browser process exits immediately.

Secondary log lines such as `inotify/max_user_watches`, missing `dbus`, or `Failed to initialize cpuinfo` are often noise on restricted hosts; the **blocking** failure is the missing display.

**Solutions:**

1. **Headless smoke test** (server starts; login still requires a previously saved profile):

   ```bash
   uab start --headless
   ```

   Or in config (`config/default.yaml` / `~/.uab/config.yaml`):

   ```yaml
   browser:
     headless: true
   ```

2. **Virtual framebuffer** (headed Chromium without a physical monitor):

   ```bash
   sudo apt install -y xvfb
   xvfb-run -a uab start
   ```

   Completing web login may still need VNC or another way to interact with the virtual display.

3. **Real desktop session**  
   Run `uab start` on a machine with X11/Wayland (or a full Kali desktop), log in once in the opened browser, then reuse the same `user_data_dir` (`~/.uab/browser_data`). After cookies exist, `--headless` can work for later runs.

4. **Check display:**

   ```bash
   echo $DISPLAY
   ```

   Empty usually means headed mode will fail.

Do not assume Android/Termux/Kali work for interactive login without one of the approaches above (or a future Existing Browser Mode).

---

## 18. Hermes / OpenHands integration

Integration is **configuration-only** on the agent side (no Bridge code changes required).

### Pattern

1. Start Bridge: `uab start` (log into the web UIs in the managed browser window).
2. Point the agent’s OpenAI-compatible provider at:
   - **Base URL:** `http://127.0.0.1:3927/v1`
   - **API key:** any non-empty string (ignored)
   - **Model:** e.g. `chatgpt`, `gemini-2.5-pro`, `grok-3`

### Hermes

Configure custom OpenAI provider / base URL + model as supported by Hermes’ provider settings.  
Hermes keeps planning, tools, memory, and terminal; only completions go to the Bridge.

### OpenHands

Set LLM `base_url` / `model` / `api_key` in OpenHands config (UI or `config.toml`) to the same endpoint.  
OpenHands retains its full agent loop.

### Force new web chat

```json
{
  "model": "chatgpt",
  "messages": [{"role": "user", "content": "Hello"}],
  "force_new_session": true
}
```

There are **no** Hermes- or OpenHands-specific plugins inside this repository—only the generic OpenAI-compatible surface.

---

## 19. GitHub / project workflow

Suggested workflow (not enforced by tooling in-repo beyond pytest):

1. Feature branches per step or provider.
2. `pytest` before merge.
3. Keep adapters’ selectors updated when web UIs change.
4. Do not expand Bridge scope into tool execution or agent planning without an explicit architecture change (would leave Option A).

Packaging: `pyproject.toml` defines package `universal-ai-bridge`, script entry point `uab = uab.cli:main`, and optional `[dev]` deps (`pytest`, `pytest-asyncio`, `ruff`).

---

## 20. Current MVP implementation status

| Area | Status |
|------|--------|
| Thin Provider architecture | Implemented |
| BrowserMode abstraction | Implemented |
| ManagedBrowserMode (Playwright persistent) | Implemented |
| ExistingBrowserMode | Stub only |
| ChatGPTAdapter | Implemented (DOM heuristics) |
| GeminiAdapter | Implemented (DOM heuristics) |
| GrokAdapter | Implemented (DOM heuristics) |
| AdapterRegistry | Implemented |
| SessionManager | Implemented |
| ProviderService | Implemented |
| FastAPI `/v1/chat/completions` + `/v1/models` + `/health` | Implemented |
| Streaming SSE | Implemented |
| CLI start/status/models/session/config | Implemented |
| Security length + rate limit + approval modes | Implemented |
| CLI approval callback | Implemented |
| Config YAML | Implemented |
| Automated tests (106) | Implemented |
| Live E2E against real logged-in ChatGPT/Gemini/Grok | **Not** in CI; requires manual login |
| Official API backends | Not used (by design) |
| Tool execution inside Bridge | Not present (by design) |
| Android / Termux / Kali packages | Not present |

---

## 21. Known limitations

1. **UI fragility** — Selectors break when ChatGPT / Gemini / Grok change their DOM. Fallback chains help but are not self-healing.
2. **Login is manual** — User must log in inside the managed browser profile; no automated OAuth/password flow.
3. **ToS / account risk** — Automating web UIs typically violates provider terms; risk is on the operator.
4. **Streaming quality** — Based on polling visible text; can miss tokens, duplicate, or lag versus official APIs.
5. **One preferred session per provider** — Fine for many agents; not a full multi-conversation manager UI.
6. **No HTTP API authentication** — Relies on localhost binding.
7. **Existing Browser Mode missing** — Cannot yet attach to a user’s already-open normal Chrome session.
8. **No CAPTCHA / bot-detection bypass** beyond light launch flags.
9. **Conversation IDs** — Web UIs rarely expose stable IDs; `conversation_id` on sessions is often unset.
10. **Platform support** — Validated path is desktop Linux-class environments with Playwright Chromium.
11. **Headed mode requires a display** — Default `headless: false` fails with `TargetClosedError` / “Missing X server or $DISPLAY” on SSH-only, headless, or many Kali/Termux/proot hosts. Use `uab start --headless`, `xvfb-run -a uab start`, or a real GUI session (see §17.1).

---

## 22. Future roadmap (not implemented)

- **Existing Browser Mode** (CDP attach and/or browser extension) implementing the same `BrowserMode` interface.
- Hardening streaming turn-detection per provider.
- Optional `GET/POST /v1/sessions` management API.
- Additional providers via new `ProviderAdapter` classes + registry registration.
- Optional API token for non-localhost deployments.
- Packaging improvements (binaries, systemd unit examples).
- Documented, tested Termux/Android path only if BrowserMode strategy is solved.

---

## 23. Important design decisions and rationale

| Decision | Why |
|----------|-----|
| **Thin Provider (Option A)** | Matches the original goal: reuse Hermes/OpenHands without forking their agent cores. |
| **OpenAI-compatible HTTP** | Maximum drop-in compatibility; most agents already support custom base URLs. |
| **BrowserMode abstraction first** | Allows Managed MVP now and Existing mode later without rewriting adapters or core. |
| **Playwright persistent context** | Practical way to keep login state; mature async Python support. |
| **Three first-class adapters in MVP** | User requirement; shared interface keeps future providers cheap. |
| **Selector fallback chains** | Web UIs change often; single selectors fail too quickly. |
| **No tools in the Bridge** | Clear security boundary; agents already have tool systems. |
| **Localhost default** | Reduces remote abuse surface while the API has no auth. |
| **Security as optional gates** | Length/rate/approval without turning the Bridge into an agent runtime. |
| **Mocks for adapter unit tests** | CI can run without real provider accounts; live login remains a manual step. |
| **Session reuse per provider** | Simple default for continuous agent loops; `force_new_session` escapes when needed. |

---

## 24. Quick reference — operator commands

```bash
pip install -e ".[dev]"
playwright install chromium

uab start                 # log in to web UIs in the opened browser
uab status                # health + models
uab models

# Agent / client
export OPENAI_BASE_URL=http://127.0.0.1:3927/v1
export OPENAI_API_KEY=dummy
# model = chatgpt | gemini-2.5-pro | grok-3 | …
```

---

*End of DOCUMENTATION.md — reflects UniversalAIBridge MVP 0.1.0 as implemented in the repository.*
