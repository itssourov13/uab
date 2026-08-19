"""RBAC engine — control-plane authorization only (Phase 7.2).

Does not authorize tool calls; PolicyEngine remains sole tool authorizer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from agent_runtime.platform.models import EntityStatus
from agent_runtime.platform.store import PlatformStore

# Built-in role → permissions
BUILTIN_ROLES: dict[str, frozenset[str]] = {
    "owner": frozenset(
        {
            "org:read",
            "org:update",
            "project:create",
            "project:read",
            "project:update",
            "project:delete",
            "member:read",
            "member:manage",
            "task:create",
            "task:read",
            "task:start",
            "task:pause",
            "task:resume",
            "task:cancel",
            "approval:list",
            "approval:resolve",
            "report:read",
            "audit:read",
            "apikey:create",
            "apikey:revoke",
            "policy:read",
            "policy:manage",
            "toolpack:read",
            "toolpack:manage",
            "engagement:read",
            "engagement:manage",
        }
    ),
    "admin": frozenset(
        {
            "org:read",
            "project:create",
            "project:read",
            "project:update",
            "member:read",
            "member:manage",
            "task:read",
            "report:read",
            "audit:read",
            "apikey:create",
            "apikey:revoke",
            "policy:read",
            "policy:manage",
            "toolpack:read",
            "toolpack:manage",
            "engagement:read",
            "engagement:manage",
        }
    ),
    "operator": frozenset(
        {
            "project:read",
            "task:create",
            "task:read",
            "task:start",
            "task:pause",
            "task:resume",
            "task:cancel",
            "report:read",
            "policy:read",
            "toolpack:read",
            "engagement:read",
        }
    ),
    "approver": frozenset(
        {
            "project:read",
            "task:read",
            "approval:list",
            "approval:resolve",
            "report:read",
        }
    ),
    "viewer": frozenset(
        {
            "project:read",
            "task:read",
            "report:read",
            "audit:read",
        }
    ),
    "auditor": frozenset(
        {
            "project:read",
            "report:read",
            "audit:read",
        }
    ),
}


@dataclass
class AuthzDecision:
    allowed: bool
    reason: str = ""
    permission: str = ""


@dataclass
class RbacEngine:
    store: PlatformStore

    def permissions_for_roles(self, roles: list[str]) -> set[str]:
        perms: set[str] = set()
        for r in roles:
            perms |= set(BUILTIN_ROLES.get(r.lower(), frozenset()))
        return perms

    def project_roles(self, project_id: str, principal_id: str) -> list[str]:
        m = self.store.get_project_membership(project_id, principal_id)
        if not m or m.status != EntityStatus.ACTIVE:
            return []
        role = (m.role_hint or "").strip().lower()
        return [role] if role else []

    def org_roles(self, org_id: str, principal_id: str) -> list[str]:
        m = self.store.get_org_membership(org_id, principal_id)
        if not m or m.status != EntityStatus.ACTIVE:
            return []
        role = (m.role_hint or "").strip().lower()
        return [role] if role else []

    def authorize(
        self,
        *,
        principal_id: str,
        permission: str,
        org_id: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> AuthzDecision:
        """Deny by default. Project ops require project membership + role perms."""
        resource, _, action = permission.partition(":")
        if not resource or not action:
            return AuthzDecision(False, "invalid_permission", permission)

        roles: list[str] = []
        if project_id:
            proj = self.store.get_project(project_id, org_id=org_id)
            if proj is None:
                return AuthzDecision(False, "project_not_found", permission)
            if org_id and proj.org_id != org_id:
                return AuthzDecision(False, "org_mismatch", permission)
            # Explicit disabled membership blocks even org-owner fallback
            m = self.store.get_project_membership(project_id, principal_id)
            if m is not None and m.status.value != "active":
                return AuthzDecision(False, "membership_disabled", permission)
            roles = self.project_roles(project_id, principal_id)
            if not roles and org_id:
                org_roles = self.org_roles(org_id, principal_id)
                if "owner" in org_roles:
                    roles = ["owner"]
        elif org_id:
            if self.store.get_org(org_id) is None:
                return AuthzDecision(False, "org_not_found", permission)
            roles = self.org_roles(org_id, principal_id)
        else:
            return AuthzDecision(False, "missing_scope", permission)

        if not roles:
            return AuthzDecision(False, "not_member", permission)

        perms = self.permissions_for_roles(roles)
        if permission not in perms:
            return AuthzDecision(False, "permission_denied", permission)
        return AuthzDecision(True, "ok", permission)

    def can_assign_role(self, grantor_roles: list[str], target_role: str) -> bool:
        """Prevent privilege escalation: grantor must hold target role or be owner/admin."""
        target = target_role.lower()
        if target not in BUILTIN_ROLES:
            return False
        g = {r.lower() for r in grantor_roles}
        if "owner" in g:
            return True
        if "admin" in g and target not in ("owner",):
            return True
        return target in g
