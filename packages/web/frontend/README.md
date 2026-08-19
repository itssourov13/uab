# UAB Web Control Plane

Operator UI for **UniversalAIBridge (UAB)** — a presentation layer over the existing Control API.

This package is **not** the runtime, gateway, policy engine, or plugin system. It talks to the backend only over **HTTP and SSE**.

```text
User
  ↓
UAB Web Control Plane  (this package)
  ↓  HTTP / SSE
Control API
  ↓
Agent Runtime (tasks, RBAC, policy, executor, runners, plugins)
  ↓
UAB Gateway (src/uab)
```

Web **must not** bypass the Control API or import runtime/gateway modules.

---

## Overview

| Item | Description |
|------|-------------|
| Product | UniversalAIBridge Control Plane |
| Stack | Next.js 14, React 18, TypeScript, Tailwind, TanStack Query |
| Role | Org/project context, tasks, approvals, live events, reports, settings |
| Auth (dev) | Bearer token in localStorage; backend RBAC is authoritative |

---

## Current feature set (W1–W7)

| Milestone | Status | Scope |
|-----------|--------|--------|
| **W1** | Complete | Shell, org→project switcher, nav, product/dev settings |
| **W2** | Complete | Project workspace (header, tabs, metrics, tasks, API-gated panels) |
| **W3** | Complete | Task create, list, detail, controls, SSE, report |
| **W4** | Complete | Task-scoped approvals |
| **W5** | Complete | Settings polish, shared connection status |
| **W6** | Complete | Mobile refinement |
| **W7** | Complete | Query hygiene, event cap, accessibility |
| **W8** | **Not started** | Formal certification |

---

## Information architecture

```text
WORKSPACE
  Overview · Projects · Tasks · Approvals · Reports (limited)

ACTIVE PROJECT (when context set)
  Overview · Tasks · Capabilities* · Governance* · Team* · Reports* · Audit*

SYSTEM
  Settings (Product · Developer)
```

\* **API-gated** — honest unavailable state when Control API has no route.

---

## Project context

```text
Organization → Project → Workspace / Tasks
```

- Header **ProjectSwitcher** or Settings → Product  
- Session keys: `uab.control_token`, `uab.org_id`, `uab.project_id`  
- **Context ≠ authorization** (backend decides 401/403/404)

---

## Task lifecycle (Web-visible)

```text
Create (goal + active org/project)
  → Detail → Start/Pause/Resume/Cancel
  → Live events (SSE)
  → Approvals when API returns pending items
  → Report
```

---

## Control API routes used

| Method | Route | Purpose |
|--------|-------|---------|
| GET | `/agent/v1/health` | Connection status |
| GET | `/agent/v1/orgs` | Organizations |
| GET | `/agent/v1/orgs/{id}/projects` | Projects |
| GET | `/agent/v1/projects/{id}` | Project workspace |
| GET/POST | `/agent/v1/tasks` | List / create |
| GET | `/agent/v1/tasks/{id}` | Detail |
| POST | `/agent/v1/tasks/{id}/start\|pause\|resume\|cancel` | Controls |
| GET | `/agent/v1/tasks/{id}/report` | Report |
| GET | `/agent/v1/tasks/{id}/events` | SSE (via BFF) |
| GET | `/agent/v1/tasks/{id}/approvals` | Approvals |
| POST | `/agent/v1/tasks/{id}/approvals/{id}` | Resolve (`decision`: approve\|deny) |

Optional client methods (packs/members/audit) may 404 → ApiUnavailable.

---

## Package layout

```text
src/app/           App Router + SSE BFF
src/components/    Shell, projects, tasks, settings, ui
src/hooks/         useApiClient, useControlApiStatus
src/lib/api/       Typed client
src/lib/auth/      Session
src/lib/sse/       EventSource helper
src/styles/        Tailwind + globals
docs/              USER_GUIDE, DEVELOPER, API, SECURITY
```

---

## Security boundary

Web does **not** execute tools/plugins, call Executor/Runner/Worker/PolicyEngine, implement RBAC, or import `src/uab` / Gateway.  
Web **does** send authenticated Control API requests and render safe payloads. Tokens are masked after save.

---

## Development

```bash
cd packages/web/frontend
cp .env.example .env.local
# NEXT_PUBLIC_CONTROL_API_URL=http://127.0.0.1:8000
npm install
npm run dev
```

| Script | Purpose |
|--------|---------|
| `npm run dev` | Dev server :3000 |
| `npm run build` | Production build |
| `npm run start` | Production server |
| `npm run typecheck` | `tsc --noEmit` |
| `npm run lint` | `next lint` |

| Variable | Purpose |
|----------|---------|
| `NEXT_PUBLIC_CONTROL_API_URL` | API base URL |
| `NEXT_PUBLIC_CONTROL_API_TOKEN` | Optional default token |
| `CONTROL_API_URL` / `CONTROL_API_TOKEN` | SSE BFF server-side |

---

## Troubleshooting

| Issue | Check |
|-------|--------|
| Disconnected | Control API running? URL correct? |
| 401 | Settings → Developer token |
| 403 | Backend membership/RBAC |
| Empty approvals | Live loop may return `[]` |
| typecheck fails | `npm install` in this directory |

---

## More docs

- [docs/USER_GUIDE.md](./docs/USER_GUIDE.md)  
- [docs/DEVELOPER.md](./docs/DEVELOPER.md)  
- [docs/API.md](./docs/API.md)  
- [docs/SECURITY.md](./docs/SECURITY.md)  

## Status

```text
W1–W7 COMPLETE · W8 NOT STARTED
```
