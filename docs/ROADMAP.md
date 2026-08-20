# UniversalAIBridge — Roadmap

Status snapshot: **2026-08-20** · Version **0.1.0**

> Legend: ✅ Implemented · 🧪 Experimental / partial · ⏳ Planned

```mermaid
gantt
    title UniversalAIBridge roadmap
    dateFormat  YYYY-MM-DD
    section Gateway
    Phase 1 — MVP gateway            :done, g1, 2026-01-01, 30d
    Phase 2 — tool protocol          :done, g2, 2026-02-01, 30d
    Phase 3 — error contract         :done, g3, 2026-03-01, 30d
    Phase 4 — API token / CDP / pkg  :done, g4, 2026-04-01, 30d
    section Runtime
    Phase 4 — tasks→control API      :done, r1, 2026-04-01, 45d
    Phase 5 — durable runtime        :done, r2, 2026-06-01, 30d
    Phase 6 — plugin system          :done, r3, 2026-07-01, 30d
    Phase 7 — platform + RBAC        :done, r4, 2026-08-01, 30d
    section Web
    W1–W7 operator UI                :done, w1, 2026-05-01, 60d
    W8 certification                 :w8, 2026-09-01, 30d
```

---

## Completed

| Phase | Summary | Status |
|-------|---------|--------|
| **1** | OpenAI-compatible gateway skeleton, managed browser, ChatGPT/Gemini/Grok adapters, CLI | ✅ |
| **2** | Tool protocol, translation, results, capabilities, streaming+tools policy, sessions, adapter hardening | ✅ |
| **3** | `tool_choice`, multi-turn loops, error/retry contract, SDK-compatible docs, reference clients, observability | ✅ |
| **4.0** | Architecture freeze (docs) — gateway vs runtime split | ✅ |
| **4.1** | Optional gateway API token (`UAB_API_TOKEN`) | ✅ |
| **4.2** | ExistingBrowserMode (CDP attach) — opt-in | ✅ |
| **4.3** | Gateway packaging polish (Dockerfile, compose, manifest) | ✅ |
| **4.4** | Runtime package skeleton + Brain→UAB HTTP client | ✅ |
| **4.5** | Task state machine + durable store | ✅ |
| **4.6** | Tool registry + ToolSpec | ✅ |
| **4.7** | Policy FULL_ALLOW / ASK / DENY + scope + budgets | ✅ |
| **4.8** | Executor + fake plugins | ✅ |
| **4.9** | Autonomous loop | ✅ |
| **4.10** | Memory + context management + redaction | ✅ |
| **4.11** | Checkpoint / resume / cancel | ✅ |
| **4.12** | Reports / findings (builder + renderers) | ✅ |
| **4.13** | Runtime Control API (`/agent/v1`) | ✅ |
| **4.14** | Stdlib tool plugins (`agent_tools_stdlib`) | ✅ |
| **4.15** | E2E checklist + provider fallback docs | ✅ |
| **5.1** | Durable worker, leases, checkpoint stores | ✅ |
| **5.2** | Infrastructure tests (stores, concurrency) | ✅ |
| **5.3** | Security hardening (auth, rate limits, redaction) | ✅ |
| **5.4** | Runtime certification suite | ✅ |
| **6.1** | Plugin SDK (`uab_plugin_sdk`) | ✅ |
| **6.2** | Plugin discovery | ✅ |
| **6.3** | Plugin runners (in-process / subprocess JSON IPC) | ✅ |
| **6.4** | Plugin certification suite | ✅ |
| **7.1** | Platform store (orgs, projects, members) | ✅ |
| **7.2** | RBAC (roles, permissions, principals) | ✅ |
| **7.3** | Policy packs + engagement models | ✅ |
| **7.4** | Platform certification suite | ✅ |
| **W1–W7** | Web control plane (shell, workspace, tasks, approvals, settings, mobile, perf/a11y) | ✅ |

**Test baselines:** gateway 297 · runtime 241 · SDK 14 · stdlib 9 (see [DOCUMENTATION.md §20](../DOCUMENTATION.md#20-testing)).

---

## In progress / experimental

| Item | Notes |
|------|-------|
| Runtime approvals UX | Approvals exist via Control API; UI flows are task-scoped and depend on a live ASK-policy loop |
| Platform HTTP surface | Some list routes (members, packs, engagements, audit lists) exist in models/stores but are not all exposed over HTTP |
| Web admin pages | API-gated; depend on the Control API surface above |

---

## Planned

| Milestone | Goal |
|-----------|------|
| **W8** | Formal web certification (release gate) |
| **Control API expansion** | Packs / members / engagements / audit list endpoints over HTTP |
| **Production web session auth** | Replace dev localStorage token with proper session/auth |
| **Multi-node operations** | Not in-tree as a product; deployment guidance only |
| **Stronger streaming turn-detection** | Per-provider, less polling lag |
| **`/v1/sessions` management API** | Optional gateway session endpoints |

---

## Explicitly not in scope until approved

- Merging the agent brain into the gateway request path
- Rewriting Hermes / OpenHands
- Hardcoding a single cybersecurity playbook as the only agent
- Container-grade isolation as a product guarantee
- Official provider APIs (the gateway uses browser sessions by design)

