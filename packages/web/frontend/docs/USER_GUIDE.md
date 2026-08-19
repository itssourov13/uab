# UAB Web Control Plane — User Guide

## Getting started

1. Start the **Control API** (agent runtime) on your machine.
2. In `packages/web/frontend`: `npm install && npm run dev`
3. Open http://localhost:3000
4. **Settings → Developer**: set bearer token if required; **Check connection**
5. Header: select **Organization** then **Project**

## Session

- Token stored locally for development (masked after save).
- Org/project context filters UI; **backend still authorizes** every request.

## Project workspace

Open a project from **Projects** or header context.

| Tab | Behavior |
|-----|----------|
| Overview | Task counts + recent tasks (from task list API) |
| Tasks | Project-filtered tasks |
| Capabilities / Governance / Team / Reports / Audit | Shown as not exposed when Control API has no route |

## Tasks

1. **Tasks → Create task** (needs active project)
2. Enter goal → Create → opens detail
3. **Start / Pause / Resume / Cancel** via Control API
4. **Approvals** section when pending items exist
5. **Live events** (SSE)
6. **Report** when available

## Approvals

- Per task only (no global inbox API).
- Approve / Reject with confirmation.
- Backend decides permission (403 if not allowed).

## Settings

- **Product**: workspace context  
- **Developer**: connection status, token, clear session  

## Errors

| Code | Meaning |
|------|---------|
| 401 | Auth / token |
| 403 | Access denied |
| 404 | Not found |
| Network | Control API unreachable |

Empty lists are not the same as 403.

## API-gated features

Tools, policies, members, engagements, global audit may show “not exposed by Control API” until backend routes exist.
