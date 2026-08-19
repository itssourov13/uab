"""PluginRunner abstraction — execution environment only (not authorization)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Optional

from agent_runtime.executor.plugin import PluginContext, PluginResult, ToolPlugin
from agent_runtime.isolation import IsolationMode


class PluginRunner(ABC):
    mode: IsolationMode

    @abstractmethod
    async def run(
        self,
        plugin: ToolPlugin,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        context: PluginContext,
        timeout_s: float,
    ) -> PluginResult:
        """Execute already-authorized plugin work."""
        ...


class UnsupportedRunner(PluginRunner):
    def __init__(self, mode: IsolationMode):
        self.mode = mode

    async def run(self, plugin, *, tool_name, arguments, context, timeout_s) -> PluginResult:
        raise RuntimeError(f"unsupported_isolation:{self.mode.value}")
