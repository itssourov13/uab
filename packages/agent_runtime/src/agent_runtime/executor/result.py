"""Structured tool execution results (Phase 4.8)."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any, Optional


class ToolResultStatus(str, enum.Enum):
    SUCCESS = "success"
    ERROR = "error"
    DENIED = "denied"
    APPROVAL_REQUIRED = "approval_required"
    TIMEOUT = "timeout"


class ToolResultCode(str, enum.Enum):
    SUCCESS = "success"
    UNKNOWN_TOOL = "unknown_tool"
    TOOL_NOT_ALLOWED = "tool_not_allowed"
    RISK_DENIED = "risk_denied"
    PERMISSION_DENIED = "permission_denied"
    SCOPE_DENIED = "scope_denied"
    BUDGET_DENIED = "budget_denied"
    APPROVAL_REQUIRED = "approval_required"
    INVALID_ARGUMENTS = "invalid_arguments"
    PLUGIN_NOT_FOUND = "plugin_not_found"
    PLUGIN_ERROR = "plugin_error"
    PLUGIN_TIMEOUT = "plugin_timeout"
    EXECUTION_ERROR = "execution_error"
    MODE_DENIED = "mode_denied"
    DENIED = "denied"


@dataclass
class ToolResult:
    tool_call_id: str
    tool_name: str
    status: ToolResultStatus
    output: Any = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    duration_ms: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_call_id": self.tool_call_id,
            "tool_name": self.tool_name,
            "status": self.status.value,
            "output": self.output,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "duration_ms": self.duration_ms,
            "metadata": dict(self.metadata),
        }

    @property
    def ok(self) -> bool:
        return self.status == ToolResultStatus.SUCCESS
