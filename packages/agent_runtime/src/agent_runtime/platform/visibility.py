
"""Brain tools[] visibility — ToolPack ∩ policy-visible (Phase 7.3)."""

from __future__ import annotations

from typing import Any, Optional

from agent_runtime.platform.packs import ToolPack
from agent_runtime.tools.registry import ToolRegistry


def openai_tools_for_project(
    registry: ToolRegistry,
    *,
    tool_pack: Optional[ToolPack] = None,
    tool_pack_snapshot: Optional[dict] = None,
    policy_mode: Optional[str] = None,
) -> list[dict]:
    if policy_mode and str(policy_mode).lower() == "deny":
        return []
    names = set(registry.list_names())
    if tool_pack_snapshot:
        enabled = set(tool_pack_snapshot.get("enabled_tools") or [])
        if enabled:
            names &= enabled
    elif tool_pack is not None and tool_pack.enabled_tools:
        names &= set(tool_pack.enabled_tools)
    return [t for t in registry.to_openai_tools() if t["function"]["name"] in names]
