# Durable Runtime Foundation (Phase 5.1)

```text
Control API → Durable TaskStore (SQLite) → Worker → AutonomousLoop
                      ↓
              Checkpoint files + ledger
                      ↓
              PolicyEngine → ToolExecutor
```

## Source of truth

**SQLite TaskStore** holds task metadata, leases, ledger, checkpoint references.  
**RuntimeHub** is an ephemeral façade; RAM is irrelevant after restart.

## Worker lease

- `claim(task_id, worker_id, lease_seconds)`
- Stale leases → `recover_stale_leases()` → `RECOVERY_REQUIRED`
- Started ledger rows → `UNKNOWN_AFTER_CRASH` (never auto-replay)

## Recovery

```text
Worker crash → New worker → recover_stale_leases
  → load task/checkpoint → inspect ledger
  → if UNKNOWN_AFTER_CRASH: stay RECOVERY_REQUIRED (no blind replay)
  → else restore counters → Policy re-eval on next tool → resume
```

Cancelled tasks never auto-resume.

## Config

Use `SqliteTaskStore(path)` for production; `InMemoryTaskStore` for unit tests.
