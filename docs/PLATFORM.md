# Platform Foundation (Phase 7.1)

## Domain

```text
Organization → Projects
Principal → OrgMembership / ProjectMembership (state only; RBAC in 7.2)
Task.org_id / Task.project_id
```

## Isolation

- `get_project(id, org_id=…)` returns **not found** if org mismatch  
- `get_for_project(task_id, project_id)` same for tasks  
- Client-supplied IDs alone are not authorization (7.2 adds RBAC)

## Control API (minimal)

- `POST/GET /agent/v1/orgs`
- `POST/GET /agent/v1/orgs/{org_id}/projects`
- `GET /agent/v1/projects/{project_id}`

## Boundary

**Future RBAC** (7.2): may principal act on resource?  
**PolicyEngine** (unchanged): may tool call execute?

Execution path unchanged: Loop → Registry → Policy → Executor → Runner → Plugin.
