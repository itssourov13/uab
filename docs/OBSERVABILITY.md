# Observability

Optional diagnostic infrastructure for UniversalAIBridge. **Disabled by default.**

## Enable

```yaml
# config/default.yaml
observability:
  enabled: true
  level: INFO
  log_tool_names: true
  log_tool_arguments: false   # keep false in production
  log_provider_content: false
```

Or in code:

```python
from uab.core.observability import ObservabilityConfig, configure_observability
configure_observability(ObservabilityConfig(enabled=True))
```

## Events

Stable names include: `request_received`, `session_selected`, `provider_request_started`,
`provider_response_received`, `tool_translation_started`, `tool_call_parsed`,
`tool_call_rejected`, `retry_started`, `retry_finished`, `completion_finished`,
`gateway_error`.

## Correlation

Events may include `request_id`, `session_id`, `provider`, `model`. No secrets.

## Privacy

- Tool **arguments** and provider **content** are not logged by default.
- Simple redaction for tokens/cookies/passwords in string fields.
- Observability is not an agent brain; it does not execute tools.

## Metrics hooks

In-process counters via `get_observability().metrics.snapshot()` and
`add_hook(callable)`. Suitable for later Prometheus/OTel export without redesign.
