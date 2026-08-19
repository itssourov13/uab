"""Deterministic local-only fake plugins for tests and demos."""

from __future__ import annotations

import json
from typing import Any

from agent_runtime.executor.plugin import PluginContext, PluginResult, ToolPlugin
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.spec import RiskClass, ToolSpec


class EchoPlugin(ToolPlugin):
    @property
    def plugin_id(self) -> str:
        return "stdlib.echo"

    @property
    def tool_spec(self) -> ToolSpec:
        return ToolSpec.create(
            "echo",
            description="Echo text (fake plugin)",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
            risk_class=RiskClass.READ,
            permissions=[],
            plugin_id=self.plugin_id,
            default_timeout_s=5.0,
        )

    async def execute(self, arguments: dict[str, Any], context: PluginContext) -> PluginResult:
        return PluginResult(output=str(arguments.get("text", "")))


class CalculatorPlugin(ToolPlugin):
    @property
    def plugin_id(self) -> str:
        return "stdlib.calculator"

    @property
    def tool_spec(self) -> ToolSpec:
        return ToolSpec.create(
            "calculator",
            description="Add two numbers (fake plugin)",
            parameters={
                "type": "object",
                "properties": {
                    "a": {"type": "number"},
                    "b": {"type": "number"},
                },
                "required": ["a", "b"],
            },
            risk_class=RiskClass.READ,
            permissions=[],
            plugin_id=self.plugin_id,
            default_timeout_s=5.0,
        )

    async def execute(self, arguments: dict[str, Any], context: PluginContext) -> PluginResult:
        a = float(arguments["a"])
        b = float(arguments["b"])
        return PluginResult(output=a + b)


class StructuredDataLookupPlugin(ToolPlugin):
    _DATA = {"version": "uab-ref", "status": "ok"}

    @property
    def plugin_id(self) -> str:
        return "stdlib.structured_data_lookup"

    @property
    def tool_spec(self) -> ToolSpec:
        return ToolSpec.create(
            "structured_data_lookup",
            description="Lookup a demo key (fake plugin)",
            parameters={
                "type": "object",
                "properties": {"key": {"type": "string"}},
                "required": ["key"],
            },
            risk_class=RiskClass.READ,
            permissions=["fs:read"],
            plugin_id=self.plugin_id,
            default_timeout_s=5.0,
        )

    async def execute(self, arguments: dict[str, Any], context: PluginContext) -> PluginResult:
        key = str(arguments.get("key", ""))
        return PluginResult(
            output=json.dumps({"key": key, "value": self._DATA.get(key)}),
        )


def register_fake_plugins(registry: ToolRegistry) -> list[ToolPlugin]:
    """Register ToolSpecs and return plugin instances for binding."""
    plugins: list[ToolPlugin] = [
        EchoPlugin(),
        CalculatorPlugin(),
        StructuredDataLookupPlugin(),
    ]
    for p in plugins:
        if not registry.contains(p.tool_spec.name):
            registry.register(p.tool_spec)
    return plugins
