# RBAC & API Keys (Phase 7.2)

**RBAC** — May this principal invoke this Control API operation?  
**PolicyEngine** — May this tool call execute?

## Built-in roles

| Role | Notable permissions |
|------|---------------------|
| Owner | Full project/org ops including approvals & keys |
| Admin | Members, keys, project update — not automatic Approver for all |
| Operator | task create/start/cancel, report read |
| Approver | approval list/resolve, task read |
| Viewer | task/report/audit read — **no start** |
| Auditor | audit/report read |

## API keys

- Hashed at rest (`sha256`)
- Secret shown once at creation
- Optional permission subset + project scope
- Never in Brain/audit/report/SSE

## Deny by default

Missing membership or permission → deny (cross-project often **not_found**).
