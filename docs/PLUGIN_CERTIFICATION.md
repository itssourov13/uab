# Plugin Ecosystem Certification (Phase 6.4)

## Zero-core-edit guarantee

Adding a capability requires:

1. Package depending on **`uab_plugin_sdk` only**
2. Entry point `uab.agent_tools`
3. Operator **enable** list
4. Policy/scope as usual

**Not** required: edits to AutonomousLoop, PolicyEngine, ToolExecutor core, ToolRegistry core, or `src/uab`.

## Pipeline

```text
Package → discover → manifest/compat → enable → Registry
  → Brain tools[] (visibility)
  → PolicyEngine (authorization)
  → ToolExecutor → PluginRunner → Plugin → Observation → Report
```

## External demo

`packages/uab_plugin_external_demo` — `external.demo` / `external_echo`

## North star

| Layer | Role |
|-------|------|
| UAB | transport |
| Runtime | orchestration / durability / policy |
| Plugins | capability |
| Policy/Scope | authorization |
| Runner | isolation environment |

Cyber tools arrive as **plugins + policy packs**, not hard-coded runtime modules.
