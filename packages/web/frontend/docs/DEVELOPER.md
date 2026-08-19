# UAB Web — Developer notes

## Architecture

```text
Next.js App Router (client-heavy interactive pages)
  → React Query
  → src/lib/api/client.ts  (typed fetch)
  → Control API

SSE: EventSource → /api/sse/tasks/[taskId] BFF → Control API events
```

Web never imports agent_runtime, uab_plugin_sdk, or src/uab.

## Conventions

- `"use client"` pages for interactive surfaces
- Query keys: `["health"]`, `["orgs"]`, `["projects", orgId]`, `["tasks"]`, `["task", id]`, `["approvals", id]`, `["report", id]`
- Session: `src/lib/auth/session.ts` (`uab.*` keys)
- Status: `useControlApiStatus` shared by shell + settings

## Components

| Area | Examples |
|------|----------|
| Shell | AppShell, ProjectSwitcher, StatusDot |
| Projects | ProjectHeader, ProjectTabs, ProjectMetricCard, ProjectTaskList, ProjectGatedPanel |
| Tasks | TaskCreateForm, TaskSummary, TaskControls, ApprovalPanel, TaskReportPanel |
| Events | EventTimeline (max 200 events) |
| Settings | ConnectionStatusPanel |
| UI | Button, Badge, Skeleton, EmptyState, ApiUnavailable, SectionHeader |

## Styling

Tailwind tokens: `surface`, `surface-raised`, `surface-border`, `ink`, `ink-muted`, `accent`, `status-*`.

## Accessibility

Skip link, `main#main-content`, aria-labels on controls/approvals, SSE aria-live, default `type="button"`.

## Security

No tool execution; no secret redisplay; project context is not authz.
