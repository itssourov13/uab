# UniversalAIBridge Roadmap

## Completed

| Phase | Summary |
|-------|---------|
| **1** | OpenAI-compatible gateway skeleton, managed browser, three providers, CLI |
| **2** | Tool protocol, translation, results, capabilities, streaming+tools policy, sessions, adapter hardening |
| **3** | `tool_choice`, multi-turn loops, error/retry contract, SDK docs, reference clients, observability |
| **4.0** | Architecture freeze (docs only) — see [PHASE4_ARCHITECTURE.md](./PHASE4_ARCHITECTURE.md) |

## Proposed Phase 4+ (not started)

| Milestone | Goal | Gateway code? |
|-----------|------|----------------|
| **4.1** | Optional API token | Small middleware; default off |
| **4.2** | ExistingBrowserMode (CDP) | `browser/` only |
| **4.3** | Gateway packaging polish | packaging |
| **4.4** | Runtime package skeleton + Brain→UAB client | **No** (`packages/agent_runtime`) |
| **4.5** | Task state machine + store | No |
| **4.6** | Tool registry + ToolSpec | No |
| **4.7** | Policy FULL_ALLOW / ASK / DENY + scope | No |
| **4.8** | Executor + fake plugins | No |
| **4.9** | Autonomous loop | No |
| **4.10** | Memory + context management | No |
| **4.11** | Checkpoint / resume / cancel | No |
| **4.12** | Reports / findings | No |
| **4.13** | Runtime control API | No |
| **4.14** | Opt-in stdlib real tools (jailed) | No |
| **4.15** | E2E checklist + provider fallback docs | Minimal |

Each milestone must keep the **gateway test suite green** and must not place tool execution inside `src/uab`.

## Explicitly not in scope until approved

- Merging agent brain into the gateway process request path  
- Rewriting Hermes/OpenHands  
- Hardcoding a single cybersecurity playbook as the only agent  
