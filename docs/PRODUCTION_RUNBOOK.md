# Production Runbook — UniversalAIBridge Phase 5

Single-node autonomous foundation. Three **separate** processes conceptually:

| Process | Role |
|---------|------|
| **Gateway** (`uab`) | `src/uab` — OpenAI-compatible transport to web AI sessions |
| **Control API** | Runtime HTTP control plane (`/agent/v1`) |
| **Worker** | Claims durable tasks and runs `AutonomousLoop` |

Do not merge tool execution into the gateway.

## Layout

- Task / lease / ledger DB: SQLite path (e.g. `~/.uab/runtime/tasks.db`)
- Audit DB: e.g. `~/.uab/runtime/audit.db`
- Checkpoints: directory of atomic JSON files
- Reports: file store directory

## Start (conceptual)

1. Start gateway (`uab start`) and complete browser logins.
2. Start Control API with Bearer token, CORS origins, rate limits configured.
3. Start worker pointed at the same SQLite task store + checkpoint dir + Brain `base_url` → gateway.

## Recovery

1. On worker death, leases expire → `recover_stale_leases()`.
2. Ledger rows still `started` → `unknown_after_crash`.
3. Task → `RECOVERY_REQUIRED` — **do not** auto-replay side-effecting tools.
4. Operator inspects ledger; cancel, mark failed, or explicit resume after reconciliation.
5. Policy is re-evaluated on any further tool calls.

## Secrets

Configure `SecretsProvider` with references only in task metadata.  
Resolved values exist only inside `ToolExecutor` → plugin call.

## Monitoring

- Task status via Control API
- SSE: `GET /agent/v1/tasks/{id}/events` (authenticated)
- Audit sequence per task
- Budget counters on task record

## Safe shutdown

1. Pause or cancel active tasks.
2. Stop accepting new claims (stop worker).
3. Stop Control API.
4. Stop gateway.

## Troubleshooting

| Symptom | Action |
|---------|--------|
| Task stuck RUNNING with dead worker | recover_stale_leases |
| RECOVERY_REQUIRED | inspect ledger; no blind retry |
| 401 on API | Bearer token / loopback policy |
| 429 | rate limit window |
| Budget TIMED_OUT after restart | expected — wall clock uses `started_at` |

## Phase 5 scope

This runbook covers **single-node** durability. Distributed workers, container isolation, and multi-tenant RBAC are Phase 6+.
