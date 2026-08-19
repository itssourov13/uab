# Stdlib Tool Plugins (Phase 4.14)

**Gateway does not execute tools. Real tool execution belongs to runtime plugins.**

```text
ToolCall → Registry → Policy → Executor → Plugin → Observation → Memory/Brain
```

## Package

`packages/agent_tools_stdlib/`

| Plugin | Tool name | Permission | Risk |
|--------|-----------|------------|------|
| EchoLocal | `echo_local` | — | read |
| TerminalExec | `terminal_exec` | process:exec | exec |
| HttpRequest | `http_request` | network:out | network |

## Discovery

Python entry points group: `uab.agent_tools`

```python
from agent_tools_stdlib import register_stdlib_plugins
plugins = register_stdlib_plugins(registry)
for p in plugins:
    executor.bind_plugin(p)
```

Third-party packages can expose the same entry point without modifying AgentLoop, PolicyEngine, or UAB Gateway.

## Terminal safety

- `argv` list only — **no shell interpolation**
- filtered environment
- cwd restricted to configured roots
- bounded stdout/stderr
- timeout + kill

## HTTP safety

- scheme allow-list (http/https)
- body size + redirect limits
- scope still enforced by PolicyEngine before dispatch

## Future plugins

nmap, httpx, ffuf, nuclei, browser, etc. register as separate packages with ToolSpec + handler — no core rewrite.
