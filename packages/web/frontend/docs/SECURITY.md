# Web security boundary

## Rules

1. Web is a **client** of the Control API only.
2. **Backend** authenticates and authorizes (RBAC, policy).
3. **Project context** is UI filtering, not access control.
4. Web does **not** execute tools, plugins, Executor, Runner, Worker.
5. Web does **not** implement PolicyEngine or frontend RBAC decisions.
6. Web does **not** import or call `src/uab` / Gateway internals.
7. Secrets: bearer token entered once, stored locally for dev, **not shown again**.
8. Reports/events rendered as text/JSON — no unsafe HTML injection.
9. SSE prefers same-origin BFF so Authorization is not put in query strings by default.

## Threat notes (dev)

LocalStorage tokens are unsuitable for production multi-user deployments. Prefer proper session cookies / identity in a later phase.
