"""Plugin discovery and registration helpers."""

from __future__ import annotations

from importlib.metadata import entry_points
from typing import TYPE_CHECKING, Iterable

if TYPE_CHECKING:
    from agent_runtime.executor.plugin import ToolPlugin
    from agent_runtime.tools.registry import ToolRegistry


def discover_entry_point_plugins(group: str = "uab.agent_tools") -> list:
    """Load plugins from Python entry points. Operator-controlled install only."""
    plugins = []
    try:
        eps = entry_points()
        selected = eps.select(group=group) if hasattr(eps, "select") else eps.get(group, [])
    except Exception:
        return plugins
    for ep in selected:
        try:
            cls = ep.load()
            plugins.append(cls())
        except Exception:
            continue
    return plugins


def register_stdlib_plugins(
    registry: "ToolRegistry",
    plugins: Iterable["ToolPlugin"] | None = None,
) -> list["ToolPlugin"]:
    """Register ToolSpecs into registry; return plugin instances for ToolExecutor.bind_plugin."""
    from agent_tools_stdlib.echo_local import EchoLocalPlugin
    from agent_tools_stdlib.http_client import HttpRequestPlugin
    from agent_tools_stdlib.terminal import TerminalExecPlugin

    instances: list = list(plugins) if plugins is not None else [
        EchoLocalPlugin(),
        TerminalExecPlugin(),
        HttpRequestPlugin(),
    ]
    for p in instances:
        spec = p.tool_spec
        if not registry.contains(spec.name):
            registry.register(spec)
    return instances
