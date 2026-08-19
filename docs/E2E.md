# End-to-End Integration (Phase 4.15)

```text
User/UI → Control API → Task Runtime → Brain → UAB Gateway
                ↓
         Tool Registry → Policy Engine → Tool Executor → Plugin
                ↓
            Observation → Brain → Report
```

## Security boundaries

- UAB Gateway **never** executes agent tools  
- PolicyEngine does not execute tools  
- ToolExecutor runs plugins **only after** PolicyDecision.allowed  
- Unregistered tools → `unknown_tool`  
- Model text cannot grant authorization  
- ASK cannot silently become FULL_ALLOW  
- DENY / scope_denied cannot be overridden by the model  

## Manual local checklist

1. Start UAB: `uab start` (managed browser; login providers)  
2. Configure runtime Brain `base_url=http://127.0.0.1:3927/v1`  
3. `register_stdlib_plugins(registry)` + bind plugins on executor  
4. Policy profile: `FULL_ALLOW` + `all_registered` + explicit permissions/scope  
5. Control API: create task → start → poll status → fetch report  
6. Validate ASK (approve/deny), DENY, out-of-scope host, cancel  

Use only `echo` / `echo_local` / `calculator` for default manual smoke tests.

## Automated E2E

`packages/agent_runtime/tests/test_phase4_15_e2e.py` uses a scripted Brain (no live browser required).
