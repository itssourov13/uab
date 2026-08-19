# Platform Security (Phase 7.4)

## Invariants

1. Org/project isolation is **deny-by-default** at the store layer (`get_project(..., org_id=)`, `get_for_project`).
2. **RBAC** authorizes Control API only; **PolicyEngine** authorizes tool calls.
3. **ToolPack** affects Brain visibility, not execution permission.
4. **Task.config_snapshot** freezes PolicyPack / ToolPack / Engagement versions.
5. **API keys** are hashed; secrets never in audit/report/SSE/Brain.
6. **Runner** never authorizes; Policy DENY → no runner start.
7. Model cannot install plugins, change packs, roles, or keys.
8. Gateway (`src/uab`) remains transport-only.

## Membership revocation

After project membership is disabled, **new** Control API actions fail RBAC.  
Running tasks may continue under their **immutable snapshot** until cancel/complete (no automatic kill in 7.4).

## Known limitations

- Single-node SQLite; not multi-region tenancy
- No OAuth/SSO
- Subprocess runner is process isolation, not a full sandbox
- Not all Control API routes fully enumerated under every permission
