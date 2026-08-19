"""Minimal plugin test harness (development helper — not production Policy/Executor)."""

from __future__ import annotations

from typing import Any, Optional

from uab_plugin_sdk.context import PluginContext, PluginResult
from uab_plugin_sdk.plugin import Plugin
from uab_plugin_sdk.validation import validate_manifest, validate_tools


class PluginTestHarness:
    """Instantiate and exercise a plugin in isolation for unit tests.

    Does NOT run PolicyEngine or ToolExecutor. Production authorization still
    requires the Runtime path.
    """

    def __init__(self, plugin: Plugin):
        self.plugin = plugin
        validate_manifest(plugin.manifest)
        self.tools = validate_tools(plugin.tools())

    def manifest_dict(self) -> dict:
        return self.plugin.manifest.to_dict()

    def tool_names(self) -> list[str]:
        return [t.name for t in self.tools]

    async def call(
        self,
        tool_name: str,
        arguments: Optional[dict[str, Any]] = None,
        *,
        context: Optional[PluginContext] = None,
    ) -> PluginResult:
        names = {t.name for t in self.tools}
        if tool_name not in names:
            return PluginResult.fail(f"unknown tool in plugin: {tool_name}", "unknown_tool")
        ctx = context or PluginContext(tool_call_id="test")
        return await self.plugin.execute(tool_name, dict(arguments or {}), ctx)
