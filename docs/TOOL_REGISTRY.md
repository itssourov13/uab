# Tool Registry (Phase 4.6)

**Package:** `packages/agent_runtime` (not the gateway)

## ToolSpec

A **declaration** of a tool: name, description, JSON Schema parameters, `risk_class`,
explicit `permissions`, timeouts, concurrency, optional `plugin_id`.

Specs are **immutable** (`frozen` dataclass). Descriptions/schemas are treated as
untrusted configuration; permissions are **never inferred** from text.

## ToolRegistry

In-memory registry of `ToolSpec` values:

- `register` / `unregister` / `get` / `contains` / `list` / `clear`
- Rejects duplicate names and invalid schemas
- Deterministic registration order
- `to_openai_tools()` → OpenAI `tools[]` for Brain → UAB

## Registration vs execution

| Layer | Role |
|-------|------|
| ToolRegistry | Declaration only |
| Policy (4.7) | FULL_ALLOW / ASK / DENY + scope |
| Executor (4.8) | Actual side effects |

The UAB **gateway** only validates tool **names** against the client-supplied `tools`
list on each request. It never loads this registry and never executes tools.

## Future plugins

A plugin will register one or more `ToolSpec` entries and provide an executor
handler in Phase 4.8+. Cyber/coding/research capabilities are added as plugins and
policy packs—not by changing `src/uab`.
