# Tool Executor (Phase 4.8)

**Package:** `packages/agent_runtime` — not the gateway.

```text
Brain → ToolCall → ToolRegistry → PolicyEngine → PolicyDecision
                                              ↓ (allowed only)
                                         ToolExecutor → Plugin → ToolResult
```

**ToolExecutor is the execution boundary. It never bypasses PolicyEngine.**

## Responsibilities

- Resolve tool via registry
- Call `PolicyEngine.evaluate`
- Refuse on denied / approval_required / unknown
- Validate arguments against ToolSpec schema
- Dispatch to bound `ToolPlugin`
- Enforce timeout from ToolSpec
- Return structured `ToolResult`

Does **not** plan, loop, call the LLM, or authorize outside PolicyEngine.

## Fake plugins (4.8)

`echo`, `calculator`, `structured_data_lookup` — local deterministic only.
No network, shell, subprocess, browser, or scanners.

## Phase 4.9

Autonomous loop will call executor per `tool_calls` and feed `role=tool` observations back to the brain.
