# Secrets (Phase 5.3)

Store **references** only in task metadata:

```yaml
secrets:
  http.bearer:
    secret_ref: project/http_token
```

`SecretsProvider.resolve()` runs **only** in `ToolExecutor` immediately before `plugin.execute`.  
Resolved values go in `PluginContext.resolved_secrets` and are cleared after the call.

Never place secrets in Brain history, memory, checkpoints, audit, SSE, or reports.

Limitation: Python cannot guarantee secure memory wiping of strings.
