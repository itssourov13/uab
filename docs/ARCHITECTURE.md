# UniversalAIBridge — Architecture Overview

## Current product (Phase 1–3)

**UAB Gateway** is a local OpenAI-compatible LLM gateway that connects clients to
authorized web sessions (ChatGPT, Gemini, Grok) via browser automation.

- **Primary API:** `POST /v1/chat/completions`, `GET /v1/models`, `GET /health`
- **Role:** translation and transport — **not** an agent runtime
- **Code root:** `src/uab/`

Detailed contracts: [OPENAI_COMPATIBILITY.md](./OPENAI_COMPATIBILITY.md),  
agent client roles: [AGENT_INTEROPERABILITY.md](./AGENT_INTEROPERABILITY.md),  
logging: [OBSERVABILITY.md](./OBSERVABILITY.md).

## Phase 4 direction (frozen)

The **public project** may grow an **Autonomous Runtime** and **Tool Executor**
as **separate** additive layers. They consume the gateway over HTTP and own
planning, policy, execution, memory, and reports.

Full freeze text, invariants, diagrams, and roadmap:

→ **[PHASE4_ARCHITECTURE.md](./PHASE4_ARCHITECTURE.md)**

## Non-negotiables

1. `src/uab` stays gateway-only.  
2. Gateway never executes tools.  
3. Existing OpenAI-compatible API remains the LLM interface.  
4. Gateway test suite remains the regression gate.
