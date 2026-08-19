# Runtime Control API (Phase 4.13)

**Package:** `packages/agent_runtime` — separate from UAB gateway (`src/uab`).

```text
Web UI → Control API (/agent/v1) → RuntimeHub → Loop → Policy → Executor
                                      ↓
                              Brain → UAB Gateway
```

**The Control API cannot bypass the PolicyEngine or directly execute tools.**

## Auth

Optional Bearer token (`api_token` / `AGENT_API_TOKEN`). Independent of gateway API token.

## Endpoints

| Method | Path | Notes |
|--------|------|-------|
| POST | `/agent/v1/tasks` | Create |
| GET | `/agent/v1/tasks` | List |
| GET | `/agent/v1/tasks/{id}` | Detail |
| POST | `.../start` | Background run (returns immediately) |
| POST | `.../pause` / `resume` / `cancel` | Cooperative control |
| GET | `.../approvals` | Pending ASK approvals |
| POST | `.../approvals/{id}` | approve \| deny |
| GET | `.../report?format=json\|markdown` | Phase 4.12 report |

## Long-running tasks

`start` schedules the loop with `asyncio.create_task` and returns task status; HTTP is not held open until completion.
