# Control API Security (Phase 5.3)

- Bearer token with `hmac.compare_digest`
- Optional require-auth for non-loopback when no token configured
- In-process rate limiting (429)
- CORS only when origins explicitly configured (no wildcard default)
- Request validation (goal/metadata size, event cursor)
- Auth covers tasks, reports, approvals, SSE

Does **not** authorize tools — PolicyEngine remains sole tool authorizer.
