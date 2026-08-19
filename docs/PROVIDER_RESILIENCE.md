# Provider Resilience (Phase 4.15)

## FallbackBrain

```python
from agent_runtime.brain import FallbackBrain, OpenAICompatBrain
brain = FallbackBrain(primary=OpenAICompatBrain(cfg_a), fallback=OpenAICompatBrain(cfg_b))
```

On retryable codes (`timeout`, `provider_unavailable`, `rate_limited`, …) the fallback is tried once per `complete()` call.

## Rules

- Fallback stays inside **BrainBackend** — loop/policy/executor unchanged  
- Failure never bypasses PolicyEngine, budgets, or scope  
- `not_logged_in` / non-retryable errors are not auto-fallback by default  
