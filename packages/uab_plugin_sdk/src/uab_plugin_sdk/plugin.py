"""Public Plugin protocol."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from uab_plugin_sdk.context import PluginContext, PluginResult
from uab_plugin_sdk.manifest import PluginManifest
from uab_plugin_sdk.tool import ToolDeclaration


class Plugin(ABC):
    """External plugins implement this interface.

    Authorization and execution scheduling are Runtime responsibilities.
    Plugins only implement capability logic.
    """

    @property
    @abstractmethod
    def manifest(self) -> PluginManifest:
        ...

    @abstractmethod
    def tools(self) -> list[ToolDeclaration]:
        """Declare tools provided by this plugin."""
        ...

    @abstractmethod
    async def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        context: PluginContext,
    ) -> PluginResult:
        ...
