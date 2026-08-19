# Policy Engine (Phase 4.7)

**Package:** `packages/agent_runtime` — **not** the UAB gateway.

```text
Brain → ToolCall → ToolRegistry → PolicyEngine → PolicyDecision
                                              ↓
                                    ToolExecutor (Phase 4.8)
                                              ↓
                                         Observation → Brain
```

## Modes

| Mode | Behavior |
|------|----------|
| **FULL_ALLOW** | Authorize **registered** tools that satisfy risk/permission/scope/budget rules |
| **ASK** | Return `approval_required` — no execution |
| **DENY** | Return `denied` — no execution |

`all_registered: true` means every tool in the **ToolRegistry**, not arbitrary OS executables.

## Configuration controls authorization

UAB does **not** impose a universal cybersecurity authorization policy.  
Authorization is configurable by the deployment/operator.

FULL_ALLOW authorizes all registered capabilities that satisfy the explicitly configured
policy, scope, permissions, and budgets. Risk classes are never permanently blocked in code.

## Precedence (deterministic)

1. Unknown tool  
2. Explicit denied tool  
3. Explicit denied permission  
4. Explicit denied risk class  
5. Scope violation  
6. Budget violation  
7. Missing required permission (when allow-list set)  
8. Explicit tool allow-list / `all_registered`  
9. Risk-class allow-list  
10. Mode (FULL_ALLOW / ASK / DENY)  

Explicit DENY never overridden by broad ALLOW.

## Security

LLM prompts, tool descriptions, and arguments cannot bypass policy.  
Policy evaluation performs **no** network, DNS, subprocess, or tool execution.

## Future

Phase 4.8 ToolExecutor consumes `PolicyDecision.allowed` before side effects.
