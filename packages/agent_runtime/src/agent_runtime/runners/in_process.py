"""Default in-process runner — existing semantics."""

from __future__ import annotations

import asyncio
from typing import Any

from agent_runtime.executor.plugin import PluginContext, PluginResult, ToolPlugin
from agent_runtime.isolation import IsolationMode
from agent_runtime.runners.base import PluginRunner


class InProcessRunner(PluginRunner):
    mode = IsolationMode.IN_PROCESS

    async def run(
        self,
        plugin: ToolPlugin,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        context: PluginContext,
        timeout_s: float,
    ) -> PluginResult:
        return await asyncio.wait_for(plugin.execute(arguments, context), timeout=timeout_s)
