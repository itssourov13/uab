"""PolicyEngine — authorization only (Phase 4.7). Never executes tools."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from agent_runtime.policy.decision import DecisionCode, DecisionKind, PolicyDecision
from agent_runtime.policy.profile import PolicyMode, PolicyProfile
from agent_runtime.policy.scope import evaluate_scope
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.tools.spec import ToolSpec


@dataclass
class TaskPolicyContext:
    """Budget usage counters from the task (read-only for policy)."""

    iteration_count: int = 0
    tool_call_count: int = 0
    wall_time_s: float = 0.0
    per_tool_calls: Optional[dict[str, int]] = None


class PolicyEngine:
    """Deterministic, tool-agnostic authorization."""

    def __init__(self, profile: PolicyProfile, registry: ToolRegistry):
        self.profile = profile
        self.registry = registry

    def evaluate(
        self,
        tool_name: str,
        arguments: Optional[dict[str, Any]] = None,
        *,
        task: Optional[TaskPolicyContext] = None,
    ) -> PolicyDecision:
        arguments = arguments if isinstance(arguments, dict) else {}
        pid = self.profile.id
        rules: list[str] = []

        # 1. Unknown / invalid tool
        spec = self.registry.get(tool_name)
        if spec is None:
            return PolicyDecision(
                decision=DecisionKind.DENIED,
                code=DecisionCode.UNKNOWN_TOOL,
                allowed=False,
                requires_approval=False,
                tool_name=tool_name,
                reason="Tool is not registered",
                policy_id=pid,
                matched_rules=("unknown_tool",),
            )

        risk = spec.risk_class.value

        # 2. Explicit denied tool
        if tool_name in self.profile.tool_policy.denied_tools:
            return PolicyDecision(
                decision=DecisionKind.DENIED,
                code=DecisionCode.TOOL_NOT_ALLOWED,
                allowed=False,
                requires_approval=False,
                tool_name=tool_name,
                risk_class=risk,
                reason="Tool is explicitly denied by policy",
                policy_id=pid,
                matched_rules=("denied_tools",),
            )

        # 3. Explicit denied permissions
        for perm in spec.permissions:
            if perm in self.profile.denied_permissions:
                return PolicyDecision(
                    decision=DecisionKind.DENIED,
                    code=DecisionCode.PERMISSION_DENIED,
                    allowed=False,
                    requires_approval=False,
                    tool_name=tool_name,
                    risk_class=risk,
                    reason=f"Permission denied: {perm}",
                    policy_id=pid,
                    matched_rules=("denied_permissions",),
                    details={"permission": perm},
                )

        # 4. Explicit denied risk class
        if risk in self.profile.denied_risk_classes:
            return PolicyDecision(
                decision=DecisionKind.DENIED,
                code=DecisionCode.RISK_DENIED,
                allowed=False,
                requires_approval=False,
                tool_name=tool_name,
                risk_class=risk,
                reason=f"Risk class denied: {risk}",
                policy_id=pid,
                matched_rules=("denied_risk_classes",),
            )

        # 5. Scope
        ok, scope_reason = evaluate_scope(arguments, self.profile.scope)
        if not ok:
            return PolicyDecision(
                decision=DecisionKind.DENIED,
                code=DecisionCode.SCOPE_DENIED,
                allowed=False,
                requires_approval=False,
                tool_name=tool_name,
                risk_class=risk,
                reason=scope_reason,
                policy_id=pid,
                matched_rules=("scope",),
            )
        if scope_reason != "no_scope_restriction":
            rules.append(f"scope:{scope_reason}")

        # 6. Budgets
        budget_decision = self._check_budgets(tool_name, task)
        if budget_decision is not None:
            return budget_decision

        # 7. Required permissions must be allowed when allow-list of permissions is non-empty
        if self.profile.allowed_permissions:
            for perm in spec.permissions:
                if perm not in self.profile.allowed_permissions:
                    return PolicyDecision(
                        decision=DecisionKind.DENIED,
                        code=DecisionCode.PERMISSION_DENIED,
                        allowed=False,
                        requires_approval=False,
                        tool_name=tool_name,
                        risk_class=risk,
                        reason=f"Permission not in allowed_permissions: {perm}",
                        policy_id=pid,
                        matched_rules=("allowed_permissions",),
                        details={"permission": perm},
                    )
            rules.append("allowed_permissions")

        # 8. Explicit tool allow-list (when not all_registered)
        tp = self.profile.tool_policy
        if not tp.all_registered:
            if tp.allowed_tools and tool_name not in tp.allowed_tools:
                return PolicyDecision(
                    decision=DecisionKind.DENIED,
                    code=DecisionCode.TOOL_NOT_ALLOWED,
                    allowed=False,
                    requires_approval=False,
                    tool_name=tool_name,
                    risk_class=risk,
                    reason="Tool not in explicit allowed_tools list",
                    policy_id=pid,
                    matched_rules=("allowed_tools",),
                )
            if tp.allowed_tools:
                rules.append("allowed_tools")
            elif not tp.allowed_tools and self.profile.mode != PolicyMode.DENY:
                # neither all_registered nor allow-list → deny tools
                return PolicyDecision(
                    decision=DecisionKind.DENIED,
                    code=DecisionCode.TOOL_NOT_ALLOWED,
                    allowed=False,
                    requires_approval=False,
                    tool_name=tool_name,
                    risk_class=risk,
                    reason="No tool allow-list and all_registered is false",
                    policy_id=pid,
                    matched_rules=("empty_tool_policy",),
                )
        else:
            rules.append("all_registered")

        # 9. Risk-class allow-list when configured
        if self.profile.allowed_risk_classes:
            if risk not in self.profile.allowed_risk_classes:
                return PolicyDecision(
                    decision=DecisionKind.DENIED,
                    code=DecisionCode.RISK_DENIED,
                    allowed=False,
                    requires_approval=False,
                    tool_name=tool_name,
                    risk_class=risk,
                    reason=f"Risk class not allowed: {risk}",
                    policy_id=pid,
                    matched_rules=("allowed_risk_classes",),
                )
            rules.append("allowed_risk_classes")

        # 10. Mode
        if self.profile.mode == PolicyMode.DENY:
            return PolicyDecision(
                decision=DecisionKind.DENIED,
                code=DecisionCode.MODE_DENIED,
                allowed=False,
                requires_approval=False,
                tool_name=tool_name,
                risk_class=risk,
                reason="Policy mode is DENY",
                policy_id=pid,
                matched_rules=tuple(rules + ["mode:DENY"]),
            )

        if self.profile.mode == PolicyMode.ASK:
            return PolicyDecision(
                decision=DecisionKind.APPROVAL_REQUIRED,
                code=DecisionCode.APPROVAL_REQUIRED,
                allowed=False,
                requires_approval=True,
                tool_name=tool_name,
                risk_class=risk,
                reason="Policy mode is ASK; operator approval required",
                policy_id=pid,
                matched_rules=tuple(rules + ["mode:ASK"]),
            )

        # FULL_ALLOW
        return PolicyDecision(
            decision=DecisionKind.ALLOWED,
            code=DecisionCode.ALLOWED,
            allowed=True,
            requires_approval=False,
            tool_name=tool_name,
            risk_class=risk,
            reason="Authorized by FULL_ALLOW policy",
            policy_id=pid,
            matched_rules=tuple(rules + ["mode:FULL_ALLOW"]),
        )

    def _check_budgets(
        self, tool_name: str, task: Optional[TaskPolicyContext]
    ) -> Optional[PolicyDecision]:
        if task is None:
            return None
        b = self.profile.budgets
        if b.max_iterations is not None and task.iteration_count >= b.max_iterations:
            return PolicyDecision(
                decision=DecisionKind.DENIED,
                code=DecisionCode.BUDGET_DENIED,
                allowed=False,
                requires_approval=False,
                tool_name=tool_name,
                reason="max_iterations exhausted",
                policy_id=self.profile.id,
                matched_rules=("budget:max_iterations",),
            )
        if b.max_tool_calls is not None and task.tool_call_count >= b.max_tool_calls:
            return PolicyDecision(
                decision=DecisionKind.DENIED,
                code=DecisionCode.BUDGET_DENIED,
                allowed=False,
                requires_approval=False,
                tool_name=tool_name,
                reason="max_tool_calls exhausted",
                policy_id=self.profile.id,
                matched_rules=("budget:max_tool_calls",),
            )
        if b.max_wall_time_s is not None and task.wall_time_s >= b.max_wall_time_s:
            return PolicyDecision(
                decision=DecisionKind.DENIED,
                code=DecisionCode.BUDGET_DENIED,
                allowed=False,
                requires_approval=False,
                tool_name=tool_name,
                reason="max_wall_time exhausted",
                policy_id=self.profile.id,
                matched_rules=("budget:max_wall_time",),
            )
        per = b.per_tool_max_calls.get(tool_name)
        if per is not None and task.per_tool_calls:
            used = task.per_tool_calls.get(tool_name, 0)
            if used >= per:
                return PolicyDecision(
                    decision=DecisionKind.DENIED,
                    code=DecisionCode.BUDGET_DENIED,
                    allowed=False,
                    requires_approval=False,
                    tool_name=tool_name,
                    reason=f"per-tool limit exhausted for {tool_name}",
                    policy_id=self.profile.id,
                    matched_rules=("budget:per_tool",),
                )
        return None
