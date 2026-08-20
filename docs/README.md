# UniversalAIBridge — Documentation Index

This directory contains the subsystem documentation for **UniversalAIBridge (UAB)** — a local OpenAI-compatible LLM gateway to logged-in web AI sessions, an autonomous agent runtime, and an operator web UI.

> **Start with [DOCUMENTATION.md](../DOCUMENTATION.md)** — the long-form technical documentation with architecture diagrams. The docs below are focused references for individual subsystems.

```mermaid
flowchart LR
    MAIN["DOCUMENTATION.md"]
    GW["Gateway docs"]
    RT["Runtime docs"]
    WEB["Web docs"]
    PKG["Packaging / ops"]
    MAIN --> GW & RT & WEB & PKG
```

---

## Gateway (`src/uab`)

| Doc | Topic |
|-----|-------|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Gateway vs runtime split, high-level topology |
| [OPENAI_COMPATIBILITY.md](OPENAI_COMPATIBILITY.md) | Chat completions contract, streaming, models |
| [AGENT_INTEROPERABILITY.md](AGENT_INTEROPERABILITY.md) | Using the gateway from Hermes / OpenHands / clients |
| [PROVIDER_RESILIENCE.md](PROVIDER_RESILIENCE.md) | Error handling, retries, provider health |
| [OBSERVABILITY.md](OBSERVABILITY.md) | Logging & observability settings |
| [SSE.md](SSE.md) | Server-sent events / streaming semantics |

## Agent runtime (`packages/agent_runtime`)

### Task execution

| Doc | Topic |
|-----|-------|
| [AUTONOMOUS_LOOP.md](AUTONOMOUS_LOOP.md) | Agent loop, states, iteration model |
| [TOOL_REGISTRY.md](TOOL_REGISTRY.md) | ToolRegistry + ToolSpec |
| [TOOL_EXECUTOR.md](TOOL_EXECUTOR.md) | Executor, validation, results |
| [POLICY_ENGINE.md](POLICY_ENGINE.md) | FULL_ALLOW / ASK / DENY, scopes, budgets |
| [CONCURRENCY.md](CONCURRENCY.md) | Concurrency model |
| [ISOLATION.md](ISOLATION.md) | Isolation modes (in-process / subprocess) |

### Durability & data

| Doc | Topic |
|-----|-------|
| [DURABLE_RUNTIME.md](DURABLE_RUNTIME.md) | Durable task store, leases, worker |
| [CHECKPOINT.md](CHECKPOINT.md) | Checkpoints, resume, cancel |
| [MEMORY.md](MEMORY.md) | Memory provider, context, redaction |
| [AUDIT_EVENTS.md](AUDIT_EVENTS.md) | Typed audit event model |
| [REPORTING.md](REPORTING.md) | Report builder & renderers |

### Plugins

| Doc | Topic |
|-----|-------|
| [PLUGIN_SDK.md](PLUGIN_SDK.md) | SDK contract (manifest, tools, context) |
| [PLUGIN_DISCOVERY.md](PLUGIN_DISCOVERY.md) | Plugin discovery & loading |
| [PLUGIN_RUNNERS.md](PLUGIN_RUNNERS.md) | Runner isolation & IPC protocol |
| [PLUGIN_CERTIFICATION.md](PLUGIN_CERTIFICATION.md) | Certification checks |
| [STDLIB_PLUGINS.md](STDLIB_PLUGINS.md) | `agent_tools_stdlib` plugins |

### Platform & API

| Doc | Topic |
|-----|-------|
| [CONTROL_API.md](CONTROL_API.md) | Runtime Control API endpoints |
| [CONTROL_API_SECURITY.md](CONTROL_API_SECURITY.md) | Control API auth model |
| [PLATFORM.md](PLATFORM.md) | Orgs, projects, packs, engagements |
| [RBAC.md](RBAC.md) | Roles & permissions |
| [PROJECT_PACKS.md](PROJECT_PACKS.md) | Policy / tool packs per project |
| [PLATFORM_SECURITY.md](PLATFORM_SECURITY.md) | Platform security model |
| [SECRETS.md](SECRETS.md) | Secret provider & redaction |

## Web control plane (`packages/web/frontend`)

| Doc | Topic |
|-----|-------|
| [WEB_ARCHITECTURE.md](WEB_ARCHITECTURE.md) | Web layer architecture & boundaries |
| [WEB_UI_RUNBOOK.md](WEB_UI_RUNBOOK.md) | Running the operator UI |

## Planning, packaging & operations

| Doc | Topic |
|-----|-------|
| [PHASE4_ARCHITECTURE.md](PHASE4_ARCHITECTURE.md) | Architecture freeze (gateway/runtime split rationale) |
| [ROADMAP.md](ROADMAP.md) | Phase history and planned work |
| [PACKAGING.md](PACKAGING.md) | Packaging (Docker, entry points) |
| [PLATFORM_RUNBOOK.md](PLATFORM_RUNBOOK.md) | Platform operations |
| [PRODUCTION_RUNBOOK.md](PRODUCTION_RUNBOOK.md) | Production deployment runbook |
| [E2E.md](E2E.md) | End-to-end checklist |

