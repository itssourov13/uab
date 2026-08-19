"""SDK-only external plugin (Phase 6.4 certification).

Depends only on the public plugin SDK.
"""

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


class ExternalDemoPlugin(Plugin):
    @property
    def manifest(self) -> PluginManifest:
        return PluginManifest(
            plugin_id="external.demo",
            version="0.1.0",
            name="External Demo",
            description="Phase 6.4 certification plugin",
            isolation_default=IsolationMode.IN_PROCESS,
            provides=["external_echo"],
            min_sdk_version="0.1.0",
            min_runtime_version="0.1.0",
        )

    def tools(self) -> list[ToolDeclaration]:
        return [
            ToolDeclaration.create(
                "external_echo",
                description="Deterministic echo for certification",
                parameters={
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "host": {"type": "string"},
                    },
                    "required": ["text"],
                },
                risk_class=RiskClass.READ,
                permissions=[],
                max_concurrency=2,
            )
        ]

    async def execute(
        self, tool_name: str, arguments: dict[str, Any], context: PluginContext
    ) -> PluginResult:
        if tool_name != "external_echo":
            return PluginResult.fail(f"unknown tool {tool_name}", "unknown_tool")
        # Never echo secrets
        text = str(arguments.get("text", ""))
        if context.resolved_secrets:
            # Use secret only if present — do not put value in output
            _ = list(context.resolved_secrets.keys())
        return PluginResult.ok(
            {
                "echo": text,
                "plugin": "external.demo",
                "task_id": context.task_id,
            }
        )
