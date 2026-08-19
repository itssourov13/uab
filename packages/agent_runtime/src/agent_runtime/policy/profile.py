"""PolicyProfile — operator configuration (Phase 4.7)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from agent_runtime.tools.spec import RiskClass


class PolicyMode(str, Enum):
    FULL_ALLOW = "FULL_ALLOW"
    ASK = "ASK"
    DENY = "DENY"


@dataclass(frozen=True)
class ToolPolicy:
    """How tools are selected for authorization checks."""

    all_registered: bool = False
    allowed_tools: tuple[str, ...] = ()
    denied_tools: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScopeConfig:
    """Optional structural scope. Empty means no scope restriction."""

    hosts: tuple[str, ...] = ()
    cidrs: tuple[str, ...] = ()
    domains: tuple[str, ...] = ()
    urls: tuple[str, ...] = ()
    fs_roots: tuple[str, ...] = ()
    labels: tuple[str, ...] = ()

    def is_empty(self) -> bool:
        return not (
            self.hosts or self.cidrs or self.domains or self.urls or self.fs_roots or self.labels
        )


@dataclass(frozen=True)
class BudgetConfig:
    max_iterations: Optional[int] = None
    max_tool_calls: Optional[int] = None
    max_wall_time_s: Optional[float] = None
    per_tool_max_calls: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class PolicyProfile:
    id: str
    mode: PolicyMode = PolicyMode.DENY
    tool_policy: ToolPolicy = field(default_factory=ToolPolicy)
    allowed_risk_classes: tuple[str, ...] = ()
    denied_risk_classes: tuple[str, ...] = ()
    allowed_permissions: tuple[str, ...] = ()
    denied_permissions: tuple[str, ...] = ()
    scope: ScopeConfig = field(default_factory=ScopeConfig)
    budgets: BudgetConfig = field(default_factory=BudgetConfig)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PolicyProfile":
        mode = PolicyMode(str(data.get("mode", "DENY")).upper())
        tp = data.get("tool_policy") or {}
        tool_policy = ToolPolicy(
            all_registered=bool(tp.get("all_registered", False)),
            allowed_tools=tuple(tp.get("allowed_tools") or []),
            denied_tools=tuple(tp.get("denied_tools") or []),
        )
        sc = data.get("scope") or {}
        scope = ScopeConfig(
            hosts=tuple(sc.get("hosts") or []),
            cidrs=tuple(sc.get("cidrs") or []),
            domains=tuple(sc.get("domains") or []),
            urls=tuple(sc.get("urls") or []),
            fs_roots=tuple(sc.get("fs_roots") or []),
            labels=tuple(sc.get("labels") or []),
        )
        bd = data.get("budgets") or {}
        budgets = BudgetConfig(
            max_iterations=bd.get("max_iterations"),
            max_tool_calls=bd.get("max_tool_calls"),
            max_wall_time_s=bd.get("max_wall_time_s"),
            per_tool_max_calls=dict(bd.get("per_tool_max_calls") or {}),
        )
        return cls(
            id=str(data.get("id") or "default"),
            mode=mode,
            tool_policy=tool_policy,
            allowed_risk_classes=tuple(data.get("allowed_risk_classes") or []),
            denied_risk_classes=tuple(data.get("denied_risk_classes") or []),
            allowed_permissions=tuple(data.get("allowed_permissions") or []),
            denied_permissions=tuple(data.get("denied_permissions") or []),
            scope=scope,
            budgets=budgets,
            metadata=dict(data.get("metadata") or {}),
        )
