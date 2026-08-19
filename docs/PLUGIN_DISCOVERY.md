# Plugin Discovery (Phase 6.2)

```text
Installed package → entry point → Manifest → compat → enable filter
    → ToolRegistry → policy-visible → Brain tools[]
```

**Installed ≠ enabled · Enabled ≠ authorized · Visible ≠ executable**

Execution remains:

```text
ToolCall → Registry → PolicyEngine → Executor → Plugin
```

## Config

```yaml
plugins:
  enabled: [example.hello, stdlib.echo_local]
  disabled: [stdlib.terminal_exec]
  # allow_all_discovered: false   # production default
```

Empty `enabled` + `allow_all_discovered: false` → nothing auto-enabled.

## API

`PluginLoader(registry, PluginConfig(...))`

- `discover_and_register()` — entry points `uab.agent_tools`
- `register_sdk_plugin(plugin)` — programmatic / tests
- `openai_tools_for_brain(policy)` — visibility filter
- `bind_executor_plugins(executor)` — wire SDK plugins to executor

## Security

- Model cannot install/enable/disable plugins  
- Discovery does not execute tools  
- Disabled → `unknown_tool`  
- Policy still required at call time  
