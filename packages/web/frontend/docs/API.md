# Control API usage (Web client)

Typed in `src/lib/api/client.ts`. Base URL: `NEXT_PUBLIC_CONTROL_API_URL`.

## Used endpoints

| Method | Path | Client method |
|--------|------|----------------|
| GET | `/agent/v1/health` | `health()` |
| GET | `/agent/v1/orgs` | `listOrgs()` |
| GET | `/agent/v1/orgs/{id}/projects` | `listProjects(orgId)` |
| GET | `/agent/v1/projects/{id}` | `getProject(id)` |
| POST | `/agent/v1/tasks` | `createTask({ goal, project_id?, org_id? })` |
| GET | `/agent/v1/tasks` | `listTasks()` |
| GET | `/agent/v1/tasks/{id}` | `getTask(id)` |
| POST | `/agent/v1/tasks/{id}/start` | `startTask` |
| POST | `/agent/v1/tasks/{id}/pause` | `pauseTask` |
| POST | `/agent/v1/tasks/{id}/resume` | `resumeTask` |
| POST | `/agent/v1/tasks/{id}/cancel` | `cancelTask` |
| GET | `/agent/v1/tasks/{id}/report` | `getReport` |
| GET | `/agent/v1/tasks/{id}/events` | SSE via BFF |
| GET | `/agent/v1/tasks/{id}/approvals` | `listApprovals` |
| POST | `/agent/v1/tasks/{id}/approvals/{approval_id}` | `resolveApproval(id, "approve"\|"deny")` |

## Approval shapes (as used)

```text
ApprovalItem: approval_id, tool_call_id, tool_name, reason?
Body: { decision: "approve" | "deny" }
```

## Optional / may 404

`listAudit`, `listPolicyPacks`, `listToolPacks`, `listEngagements`, `listMembers` — UI shows ApiUnavailable.

## Errors

Client maps status → `ApiError` (`unauthorized`, `forbidden`, `not_found`, `network_error`, …).
