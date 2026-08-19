# Plugin SDK (Phase 6.1)

**Plugins provide capabilities; Runtime provides authorization and execution control.**

```text
UAB        = transport
Runtime    = orchestration / policy / durability
SDK        = plugin contract (this package)
Plugins    = capabilities
Isolation  = execution environment (metadata only in 6.1)
```

## Package

`packages/uab_plugin_sdk` — public imports under `uab_plugin_sdk`.

Plugin authors **must not** import `agent_runtime` or `src/uab`.

## PluginManifest

Package-level metadata: `plugin_id`, `version`, SDK/runtime version bounds, `isolation_default`, `provides`, optional non-secret `config_schema`.

No secrets. No authorization flags.

## ToolDeclaration

Maps to runtime ToolSpec concepts: name, schema, risk_class, permissions, timeout, max_concurrency.

## Plugin protocol

```python
class MyPlugin(Plugin):
    @property
    def manifest(self) -> PluginManifest: ...
    def tools(self) -> list[ToolDeclaration]: ...
    async def execute(self, tool_name, arguments, context) -> PluginResult: ...
```

## Context / Result

- `PluginContext.resolved_secrets` — runtime-injected, ephemeral; do not log/persist  
- `PluginResult.ok` / `PluginResult.fail`

## Test harness

`PluginTestHarness` validates manifest/tools and can call `execute` locally.  
It is **not** PolicyEngine or ToolExecutor.

## Entry points / discovery

Defined for Phase **6.2**. Group remains `uab.agent_tools`.

## Isolation runners

Phase **6.3**. 6.1 only carries `IsolationMode` metadata (default `in_process`).

## Example

See `packages/uab_plugin_sdk/examples/hello_plugin/plugin.py`.
