"""Structured policy decisions (Phase 4.7)."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any, Optional


class DecisionKind(str, enum.Enum):
    ALLOWED = "allowed"
    APPROVAL_REQUIRED = "approval_required"
    DENIED = "denied"


class DecisionCode(str, enum.Enum):
    ALLOWED = "allowed"
    APPROVAL_REQUIRED = "approval_required"
    DENIED = "denied"
    UNKNOWN_TOOL = "unknown_tool"
    TOOL_NOT_ALLOWED = "tool_not_allowed"
    RISK_DENIED = "risk_denied"
    PERMISSION_DENIED = "permission_denied"
    SCOPE_DENIED = "scope_denied"
    BUDGET_DENIED = "budget_denied"
    INVALID_ARGUMENTS = "invalid_arguments"
    MODE_DENIED = "mode_denied"


@dataclass(frozen=True)
class PolicyDecision:
    decision: DecisionKind
    code: DecisionCode
    allowed: bool
    requires_approval: bool
    tool_name: str
    risk_class: Optional[str] = None
    reason: str = ""
    policy_id: Optional[str] = None
    matched_rules: tuple[str, ...] = ()
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision.value,
            "code": self.code.value,
            "allowed": self.allowed,
            "requires_approval": self.requires_approval,
            "tool_name": self.tool_name,
            "risk_class": self.risk_class,
            "reason": self.reason,
            "policy_id": self.policy_id,
            "matched_rules": list(self.matched_rules),
            "details": dict(self.details),
        }
