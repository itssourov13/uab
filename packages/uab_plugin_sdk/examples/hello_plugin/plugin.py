"""External-style example plugin — imports only uab_plugin_sdk."""

from __future__ import annotations

from typing import Any

from uab_plugin_sdk import (
    IsolationMode,
    Plugin,
    PluginContext,
    PluginManifest,
    PluginResult,
    RiskClass,
    ToolDeclaration,
)


class HelloPlugin(Plugin):
    @property
    def manifest(self) -> PluginManifest:
        return PluginManifest(
            plugin_id="example.hello",
            version="0.1.0",
            name="Hello Example",
            description="External-style sample plugin",
            isolation_default=IsolationMode.IN_PROCESS,
            provides=["hello_echo"],
        )

    def tools(self) -> list[ToolDeclaration]:
        return [
            ToolDeclaration.create(
                "hello_echo",
                description="Echo text (example)",
                parameters={
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                },
                risk_class=RiskClass.READ,
                permissions=[],
            )
        ]

    async def execute(
        self, tool_name: str, arguments: dict[str, Any], context: PluginContext
    ) -> PluginResult:
        if tool_name != "hello_echo":
            return PluginResult.fail(f"unknown tool {tool_name}", "unknown_tool")
        # Never log or return secrets
        text = str(arguments.get("text", ""))
        return PluginResult.ok({"echo": text, "task_id": context.task_id})
