# Plugin Runners (Phase 6.3)

**Policy = authorization · Executor = execution boundary · Runner = environment**

```text
ToolCall → Registry → PolicyEngine → ToolExecutor → PluginRunner → Plugin
```

| Mode | Runner | Status |
|------|--------|--------|
| `in_process` | InProcessRunner | Default |
| `subprocess` | SubprocessRunner | JSON IPC worker |
| `container` / `remote` | UnsupportedRunner | Deterministic error |

## IPC (subprocess)

Versioned JSON on stdin/stdout. No shell. Timeouts and response size limits.

## Secrets

Resolved in Executor, passed only in IPC context for the call, cleared after.

## Security limits

Subprocess is a **process boundary**, not a full sandbox (no claimed seccomp/network isolation).

## Crash

Still Phase 5.1: `started` without complete → `unknown_after_crash` (ledger), no blind replay.
