# Web Architecture (Phase 8.1)

```text
Browser (packages/web/frontend)
    │  HTTP / SSE
    ▼
Control API (agent_runtime)  ← Phase 7
    ▼
Platform + Runtime           ← Phase 4–7
    ▼
UAB transport                ← src/uab (unchanged)
```

- **Package:** `packages/web/frontend` (Next.js 14, React, TypeScript, Tailwind)
- **No** dependency from `agent_runtime` → web
- **No** UI code in `src/uab`
- API client: `src/lib/api/client.ts`
- Session: local bearer + project context (dev); backend RBAC authoritative

## API used (existing)

- `GET /agent/v1/health`
- Orgs/projects/tasks routes as documented in Control API

## Gaps (do not patch core silently)

- SSE + `Authorization` header: browsers need cookie/proxy or documented token query if enabled later
- Full pack/engagement CRUD UI awaits 8.3; API coverage may need expansion then

## Phase 8.3 routes

- `/tools`, `/policies`, `/engagements`, `/audit`
- `/projects/[projectId]?tab=…`

Optional Control API paths (may 404 until backend exposes them):

- `GET /agent/v1/audit`
- `GET /agent/v1/orgs/{id}/policy-packs`
- `GET /agent/v1/orgs/{id}/tool-packs`
- `GET /agent/v1/projects/{id}/engagements`
- `GET /agent/v1/projects/{id}/members`
