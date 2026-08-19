# Autonomous Loop (Phase 4.9)

**Package:** `packages/agent_runtime` only. Gateway (`src/uab`) remains transport.

```text
Task → AutonomousLoop
        → BrainBackend (UAB HTTP)
        → tool_calls → Registry → Policy → Executor → observations
        → continue until stop
        → TaskRunResult
```

## State machine

`IDLE → VALIDATING → REASONING → TOOL_DISPATCH → EXECUTING → OBSERVING → CONTINUING → … → FINALIZING → DONE`

Also: `WAITING_APPROVAL` / `PAUSED`, `CANCELLED`, `FAILED`, `TIMED_OUT`.

## Stop conditions

Final assistant text without tools; max iterations / tool calls / wall time; cancel; fatal brain errors; approval pause.

## Extension hooks

- `MemoryProvider` (4.10)
- Checkpoint refs on task (4.11 resume)
- `TaskRunResult` timeline (4.12 reports)
- `approve` / `deny_approval` (4.13 control API)

Cyber capability = plugins + policy + scope — not hard-coded loop branches.
