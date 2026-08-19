# Checkpoint & Recovery (Phase 4.11)

**Package:** `packages/agent_runtime` only.

## Flow

```text
AutonomousLoop → CheckpointService → CheckpointStore (JSON files / memory)
resume → restore history/counters → PolicyEngine still gates every tool
```

## Rules

- Cancelled tasks never auto-resume
- Policy is re-evaluated on every tool after resume
- Budgets/counters restored (cannot reset by restart)
- Schema version enforced; corrupt JSON rejected
- No arbitrary object deserialization (JSON dict only)
- Tool ledger supports future idempotency / recovery_required

## Pause / Cancel

Cooperative: `request_pause`, `request_cancel` set task flags and checkpoint.
