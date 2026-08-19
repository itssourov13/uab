# Platform Runbook (Phase 7)

## Bootstrap

1. Create Organization  
2. Create Project under org  
3. Create Principal; set org + project membership `role_hint`  
4. Create/bind PolicyPack, ToolPack, Engagement  
5. Create task with `org_id` / `project_id` and `config_snapshot` from pack store  

## Troubleshooting

| Symptom | Check |
|---------|--------|
| 403 on task start | Role has `task:start`? Membership active? |
| 404 on project | Org mismatch filter or missing membership |
| Tool missing from Brain | ToolPack `enabled_tools` |
| Tool denied at run | PolicyPack mode / scope / PolicyEngine |
| API key fails | Revoked? Wrong hash? Project scope? |

## Recovery

Phase 5 lease/ledger rules unchanged. Recovered tasks should reload **task.config_snapshot**, not live project packs.
