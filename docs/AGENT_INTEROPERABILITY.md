# Agent Interoperability with UniversalAIBridge

## Roles

| Layer | Owns |
|-------|------|
| **UAB** | Gateway, OpenAI-compatible HTTP, provider routing, browser sessions, tool **translation/validation**, session isolation, structured errors |
| **Agent / client** | Planning, memory, tool **execution**, approval (ALLOW/ASK/DENY), retries, orchestration, UI |

UAB is **not** an autonomous agent runtime.

## Common contract

Any compatible client can use:

```text
base_url = http://127.0.0.1:3927/v1
POST /v1/chat/completions
```

with standard Chat Completions fields (`model`, `messages`, `tools`, `tool_choice`, `stream`)
plus UAB extensions (`session_id`, `force_new_session`).

Hermes, OpenHands, HackerAI-style apps, SDKs, and custom agents are **examples of clients**,
not architectural dependencies of UAB.

## Typical agent loop (client-owned)

1. Client sends `messages` + `tools`.
2. UAB returns `tool_calls` or text.
3. Client executes tools **locally** (or asks the user).
4. Client appends `role=tool` results to **its** history.
5. Client POSTs again; UAB translates for the web model.
6. Repeat until a final assistant message.

See also: `docs/OPENAI_COMPATIBILITY.md`.

## Reference tests

`tests/reference_clients/` simulates:

- generic Python/JS SDK-style clients
- Hermes-like / OpenHands-like / HackerAI-like message patterns
- custom multi-turn agent loops
- curl/raw HTTP

All use **fake in-memory tools** (`echo`, `calculator`, `structured_data_lookup`).
No real shell, network, or scanning.

## Security

- UAB never executes tools.
- Client tools list is the allow-list.
- Unknown tools and invalid schemas are rejected.
- Tool results are untrusted data.
