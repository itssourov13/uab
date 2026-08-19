# UniversalAIBridge — OpenAI Compatibility

UAB exposes a **Chat Completions–style** HTTP API so generic OpenAI-compatible
clients (Python/JS SDKs, curl, Hermes, OpenHands, custom agents) can use web
sessions of ChatGPT / Gemini / Grok without official provider APIs.

UAB is a **gateway/translation layer**. It does **not** execute tools, run shells,
or own agent memory.

## Endpoints

| Method | Path | Notes |
|--------|------|--------|
| `POST` | `/v1/chat/completions` | Chat + optional tools translation |
| `GET` | `/v1/models` | Model list + capability metadata |
| `GET` | `/health` | Liveness |

Default base URL: `http://127.0.0.1:3927/v1`

## Supported request fields

| Field | Behavior |
|-------|----------|
| `model` | Required (or default). Mapped to ChatGPT/Gemini/Grok adapters |
| `messages` | Required. Authoritative history |
| `stream` | `false` default; see streaming policy |
| `temperature` | Accepted; may be ignored by web UI |
| `max_tokens` / `max_completion_tokens` | Accepted; best-effort |
| `tools` | Client allow-list; enables translation path |
| `tool_choice` | `none` \| `auto` \| `required` \| forced function object |
| `session_id` | **UAB extension** — opaque session isolation key |
| `force_new_session` | **UAB extension** — new browser page under same key |

Other common OpenAI fields (`user`, `n`, `stop`, `response_format`, …) are
**accepted and ignored** (deterministic no-op). They do not change generation.

## Response shape (non-streaming)

```json
{
  "id": "chatcmpl-...",
  "object": "chat.completion",
  "created": 0,
  "model": "grok",
  "choices": [{
    "index": 0,
    "message": {
      "role": "assistant",
      "content": "... or null when tool_calls present",
      "tool_calls": [
        {
          "id": "call_uab_...",
          "type": "function",
          "function": { "name": "run_shell", "arguments": "{\"cmd\":\"ls\"}" }
        }
      ]
    },
    "finish_reason": "tool_calls"
  }]
}
```

- `function.arguments` is always a **JSON string** (OpenAI style).
- `finish_reason`: `stop` | `tool_calls`.
- No provider DOM fields are included.

## Streaming

- **Chat-only** (`stream=true`, no tools): SSE text deltas, ends with `data: [DONE]`.
- **Tools + stream**: buffered full turn → final event may include complete `tool_calls` → `[DONE]`.
- `capabilities.tool_stream` is **false** (not token-level tool streaming).

## Models & capabilities

```json
{
  "id": "grok",
  "object": "model",
  "owned_by": "universal-ai-bridge",
  "capabilities": {
    "chat": true,
    "streaming": true,
    "tools": true,
    "tool_stream": false,
    "vision": false,
    "tools_mode": "uab_translation"
  }
}
```

`tools=true` means **UAB translation**, not native provider tool APIs.

## Errors

```json
{
  "error": {
    "code": "rate_limited",
    "type": "gateway_error",
    "message": "...",
    "recoverable": true,
    "retryable": true,
    "retry_after": 5.0
  }
}
```

See Phase 3.3 error contract for code list and retry classification.

## Security

- Client `tools` is the only allow-list.
- Unknown tools / invalid schemas rejected.
- Tool args/results are untrusted data; never executed by UAB.
- No cybersecurity content filtering of authorized payloads.

## Limitations

- Web UI automation is fragile vs official APIs.
- Login is manual in the managed browser profile.
- Not a full OpenAI clone (no embeddings, images, assistants API, etc.).
- Latency and rate limits follow the web product.

## curl examples

### Chat-only

```bash
curl -s http://127.0.0.1:3927/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"grok","messages":[{"role":"user","content":"Hello"}]}'
```

### Tools + tool_choice=auto

```bash
curl -s http://127.0.0.1:3927/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model":"chatgpt",
    "messages":[{"role":"user","content":"List files"}],
    "tools":[{"type":"function","function":{"name":"run_shell","parameters":{"type":"object","properties":{"cmd":{"type":"string"}},"required":["cmd"]}}}],
    "tool_choice":"auto"
  }'
```

### tool_choice=none

```bash
curl -s http://127.0.0.1:3927/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"chatgpt","messages":[{"role":"user","content":"Hi"}],"tools":[{"type":"function","function":{"name":"run_shell","parameters":{"type":"object","properties":{"cmd":{"type":"string"}}}}}],"tool_choice":"none"}'
```

### role=tool continuation

```bash
curl -s http://127.0.0.1:3927/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model":"chatgpt",
    "session_id":"agent-1",
    "messages":[
      {"role":"user","content":"List files"},
      {"role":"assistant","tool_calls":[{"id":"call_1","type":"function","function":{"name":"run_shell","arguments":"{\"cmd\":\"ls\"}"}}]},
      {"role":"tool","tool_call_id":"call_1","content":"a.txt\nb.txt"}
    ],
    "tools":[{"type":"function","function":{"name":"run_shell","parameters":{"type":"object","properties":{"cmd":{"type":"string"}},"required":["cmd"]}}}]
  }'
```

### Streaming chat

```bash
curl -N http://127.0.0.1:3927/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"grok","stream":true,"messages":[{"role":"user","content":"Hi"}]}'
```

### Session isolation

```bash
curl -s http://127.0.0.1:3927/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"grok","session_id":"user-A","messages":[{"role":"user","content":"Hi"}]}'
```

## Python OpenAI SDK (wire shape)

```python
# Conceptual — point base_url at UAB
# from openai import OpenAI
# client = OpenAI(base_url="http://127.0.0.1:3927/v1", api_key="uab")
# client.chat.completions.create(model="grok", messages=[{"role":"user","content":"Hi"}])
```

## JavaScript OpenAI SDK (wire shape)

```js
// const client = new OpenAI({ baseURL: "http://127.0.0.1:3927/v1", apiKey: "uab" });
// await client.chat.completions.create({ model: "grok", messages: [{ role: "user", content: "Hi" }] });
```
