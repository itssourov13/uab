"""Adapt SDK ToolDeclaration / PluginResult to runtime ToolSpec / PluginResult.

Optional bridge — does not authorize or execute. Phase 6.1 compatibility only.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.executor.plugin import PluginResult as RuntimePluginResult
from agent_runtime.tools.spec import RiskClass, ToolSpec


def tool_declaration_to_spec(decl: Any, *, plugin_id: str = "") -> ToolSpec:
    """Convert uab_plugin_sdk.ToolDeclaration-like object to runtime ToolSpec."""
    risk = decl.risk_class
    risk_val = risk.value if hasattr(risk, "value") else str(risk)
    return ToolSpec.create(
        decl.name,
        description=getattr(decl, "description", "") or "",
        parameters=getattr(decl, "parameters", None) or {"type": "object", "properties": {}},
        risk_class=RiskClass(risk_val),
        permissions=list(getattr(decl, "permissions", None) or []),
        plugin_id=plugin_id,
        default_timeout_s=float(getattr(decl, "default_timeout_s", 60.0) or 60.0),
        max_concurrency=int(getattr(decl, "max_concurrency", 1) or 1),
    )


def sdk_result_to_runtime(result: Any) -> RuntimePluginResult:
    if getattr(result, "success", True):
        return RuntimePluginResult(
            output=getattr(result, "output", None),
            metadata=dict(getattr(result, "metadata", None) or {}),
        )
    raise RuntimeError(
        getattr(result, "error", None) or getattr(result, "error_code", None) or "plugin_error"
    )
