"""PluginContext / PluginResult — public execution types."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class PluginContext:
    """Runtime-provided context. Secrets are ephemeral; do not log or persist."""

    task_id: Optional[str] = None
    tool_call_id: str = ""
    session_id: Optional[str] = None
    configuration: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    # Runtime may inject resolved secrets here; never write them back to storage.
    resolved_secrets: dict[str, str] = field(default_factory=dict)


@dataclass
class PluginResult:
    success: bool = True
    output: Any = None
    error: Optional[str] = None
    error_code: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def ok(cls, output: Any = None, **metadata) -> "PluginResult":
        return cls(success=True, output=output, metadata=dict(metadata))

    @classmethod
    def fail(cls, error: str, error_code: str = "plugin_error", **metadata) -> "PluginResult":
        return cls(success=False, error=error, error_code=error_code, metadata=dict(metadata))

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "output": self.output,
            "error": self.error,
            "error_code": self.error_code,
            "metadata": dict(self.metadata),
        }
