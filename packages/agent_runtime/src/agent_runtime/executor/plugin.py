"""Plugin interface — implementation bound to a ToolSpec (Phase 4.8)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from agent_runtime.tools.spec import ToolSpec


@dataclass
class PluginContext:
    """Execution context passed to plugins.

    resolved_secrets: ephemeral map injected only for this call; never log/persist.
    """

    task_id: Optional[str] = None
    session_id: Optional[str] = None
    tool_call_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    resolved_secrets: dict[str, str] = field(default_factory=dict)


@dataclass
class PluginResult:
    output: Any
    metadata: dict[str, Any] = field(default_factory=dict)


class ToolPlugin(ABC):
    """A plugin provides ToolSpec + execute(). No policy decisions here."""

    @property
    @abstractmethod
    def plugin_id(self) -> str:
        ...

    @property
    @abstractmethod
    def tool_spec(self) -> ToolSpec:
        ...

    @abstractmethod
    async def execute(self, arguments: dict[str, Any], context: PluginContext) -> PluginResult:
        ...
