# Concurrency (Phase 5.2)

```text
Brain tool_calls → Policy each → ConcurrencyScheduler → ToolExecutor
```

Limits: **global → task → ToolSpec.max_concurrency**.

Results preserve call order. Checkpoint after parallel batch barrier (loop continues to checkpoint after tools). Wall-time budgets use persisted `started_at`.
