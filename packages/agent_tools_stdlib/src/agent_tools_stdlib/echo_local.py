"""Safe local echo plugin (no network/shell)."""

from __future__ import annotations

from typing import Any

from agent_runtime.executor.plugin import PluginContext, PluginResult, ToolPlugin
from agent_runtime.tools.spec import RiskClass, ToolSpec


class EchoLocalPlugin(ToolPlugin):
    @property
    def plugin_id(self) -> str:
        return "stdlib.echo_local"

    @property
    def tool_spec(self) -> ToolSpec:
        return ToolSpec.create(
            "echo_local",
            description="Echo text locally (stdlib demo plugin)",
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
        return PluginResult(
            output={"echo": str(arguments.get("text", ""))},
            metadata={"plugin_id": self.plugin_id},
        )
