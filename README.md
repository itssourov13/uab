# UniversalAIBridge

**Thin LLM provider** that lets existing agents (Hermes, OpenHands, and others) use **logged-in web AI sessions** (ChatGPT, Gemini, Grok) instead of official APIs.

Agents keep 100% of their own planning, memory, tools, terminal, and filesystem handling.  
UniversalAIBridge only replaces the LLM backend.

```
Agent  →  OpenAI-compatible HTTP  →  UniversalAIBridge  →  Browser (Playwright)  →  ChatGPT / Gemini / Grok web UI
```

## Status

MVP complete (Steps 1–10):

- Managed browser mode (Playwright persistent profile)
- First-class adapters: **ChatGPT**, **Gemini**, **Grok**
- Session manager with reuse + force-new
- OpenAI-compatible `/v1/chat/completions` (streaming + non-streaming)
- Security policy (length limits, rate limits, approval modes)
- CLI: `start`, `status`, `models`, `session`, `config`

## Quick start

```bash
# Install
cd universal-ai-bridge
pip install -e ".[dev]"
playwright install chromium

# Start the daemon (opens a visible browser by default so you can log in)
uab start

# If you see TargetClosedError / Missing X server / $DISPLAY (no GUI):
uab start --headless
# or:  xvfb-run -a uab start

# In another terminal – check health
uab status
```

Point any OpenAI-compatible client at:

```
Base URL:  http://127.0.0.1:3927/v1
API key:   any-string (ignored)
Model:     chatgpt | chatgpt-4o | gemini-2.5-pro | grok-3 | …
```

### Example (curl)

```bash
curl http://127.0.0.1:3927/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "chatgpt",
    "messages": [{"role": "user", "content": "Say hello"}],
    "stream": false
  }'
```

### Example (OpenAI Python SDK)

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:3927/v1", api_key="dummy")
resp = client.chat.completions.create(
    model="chatgpt",
    messages=[{"role": "user", "content": "Hello from UniversalAIBridge"}],
)
print(resp.choices[0].message.content)
```

## Architecture (Option A – Thin Provider)

```
Existing Agents (Hermes / OpenHands / …)
        │  OpenAI-compatible HTTP
        ▼
UniversalAIBridge Core
  • Provider Interface
  • Session Manager
  • Security Policy + Approval
  • Logging
        │
        ▼
BrowserMode (abstract)
  └── ManagedBrowserMode (Playwright persistent)   ← MVP
  └── ExistingBrowserMode (CDP / Extension)        ← future
        │
        ▼
ProviderAdapter
  ├── ChatGPTAdapter
  ├── GeminiAdapter
  └── GrokAdapter
```

- **No tool execution** inside the Bridge – agents own tools.
- **BrowserMode** abstraction allows adding “attach to already-open browser” later without redesign.
- All three providers share the same `ProviderAdapter` interface; new providers are pluggable.

## Configuration

`config/default.yaml` (or `~/.uab/config.yaml`):

```yaml
server:
  host: "127.0.0.1"
  port: 3927

browser:
  mode: "managed"
  user_data_dir: "~/.uab/browser_data"
  headless: false          # keep false so you can log in
  slow_mo: 50

providers:
  default: "chatgpt"

security:
  approval_mode: "off"     # off | on-new-session | always
  max_message_length: 100000
  rate_limit_per_minute: 20

logging:
  level: "INFO"
  file: "~/.uab/uab.log"
```

## CLI

| Command | Description |
|---------|-------------|
| `uab start` | Start daemon (browser + HTTP server) |
| `uab status` | Health check + list models |
| `uab models` | Print model IDs |
| `uab session list` | Show session policy notes |
| `uab session new [--provider …]` | Example JSON for a fresh conversation |
| `uab config` | Dump effective config |
| `uab version` | Version |

## Using with Hermes / OpenHands

### Hermes

Configure the LLM provider to use a custom OpenAI-compatible endpoint:

```yaml
# example Hermes provider config
provider: openai
base_url: http://127.0.0.1:3927/v1
api_key: dummy
model: chatgpt          # or gemini-2.5-pro / grok-3
```

Hermes keeps its own planning, tools, memory, and terminal. Only the LLM calls go through the Bridge.

### OpenHands

In OpenHands settings / `config.toml` (or UI):

```toml
[llm]
model = "chatgpt"
base_url = "http://127.0.0.1:3927/v1"
api_key = "dummy"
```

Same principle: OpenHands retains its full agent loop; the Bridge is only the model backend.

### Force a new web conversation

Add to the request body (supported extension):

```json
{
  "model": "chatgpt",
  "messages": [...],
  "force_new_session": true
}
```

## Security notes

- Binds to **localhost only** by default.
- Optional **approval gate** (`on-new-session` / `always`) with CLI prompt.
- Per-provider rate limiting and max message length.
- The Bridge never executes local tools; that remains the agent’s responsibility.
- Web UI automation may violate provider Terms of Service – use for personal/experimental purposes only. Account risk is on the user.

## Development

```bash
pip install -e ".[dev]"
playwright install chromium
pytest
```

### Project layout

```
src/uab/
  cli.py              # CLI
  server.py           # FastAPI OpenAI-compatible server
  core/
    provider.py       # ProviderService
    session.py        # SessionManager
    security.py       # Policy + approval
    logging.py
  browser/
    base.py           # BrowserMode ABC
    managed.py        # Playwright persistent
    existing.py       # stub for future CDP/extension
  adapters/
    base.py           # ProviderAdapter ABC
    chatgpt.py
    gemini.py
    grok.py
    registry.py
  models/types.py
```

## Documentation

- [Architecture overview](docs/ARCHITECTURE.md)
- [Phase 4 architecture freeze](docs/PHASE4_ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [OpenAI compatibility](docs/OPENAI_COMPATIBILITY.md)

## Roadmap (post-MVP)

- Existing Browser Mode (attach to already-logged-in Chrome via CDP / extension)
- Stronger streaming turn-detection per provider
- Optional `/v1/sessions` management API
- More providers via the same `ProviderAdapter` interface

## License

MIT
