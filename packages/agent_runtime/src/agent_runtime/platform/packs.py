"""PolicyPack, ToolPack, Engagement — data only (Phase 7.3)."""

from __future__ import annotations

import copy
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_policy_pack_id() -> str:
    return f"pp_{uuid.uuid4().hex[:12]}"


def new_tool_pack_id() -> str:
    return f"tp_{uuid.uuid4().hex[:12]}"


def new_engagement_id() -> str:
    return f"eng_{uuid.uuid4().hex[:12]}"


@dataclass
class PolicyPack:
    """Serializable PolicyProfile configuration — not a second policy engine."""

    org_id: str
    name: str
    id: str = field(default_factory=new_policy_pack_id)
    version: str = "1"
    description: str = ""
    status: str = "active"
    # Compatible with PolicyProfile fields
    mode: str = "full_allow"  # full_allow | ask | deny
    all_registered: bool = True
    allowed_tools: list[str] = field(default_factory=list)
    denied_tools: list[str] = field(default_factory=list)
    denied_risk_classes: list[str] = field(default_factory=list)
    denied_permissions: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=_utcnow)
    updated_at: datetime = field(default_factory=_utcnow)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["created_at"] = self.created_at.isoformat()
        d["updated_at"] = self.updated_at.isoformat()
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PolicyPack":
        return cls(
            id=str(data["id"]),
            org_id=str(data["org_id"]),
            name=str(data["name"]),
            version=str(data.get("version") or "1"),
            description=str(data.get("description") or ""),
            status=str(data.get("status") or "active"),
            mode=str(data.get("mode") or "full_allow"),
            all_registered=bool(data.get("all_registered", True)),
            allowed_tools=list(data.get("allowed_tools") or []),
            denied_tools=list(data.get("denied_tools") or []),
            denied_risk_classes=list(data.get("denied_risk_classes") or []),
            denied_permissions=list(data.get("denied_permissions") or []),
            created_at=datetime.fromisoformat(data["created_at"])
            if isinstance(data.get("created_at"), str)
            else data.get("created_at") or _utcnow(),
            updated_at=datetime.fromisoformat(data["updated_at"])
            if isinstance(data.get("updated_at"), str)
            else data.get("updated_at") or _utcnow(),
        )

    def snapshot(self) -> dict[str, Any]:
        """Immutable copy for task binding."""
        return copy.deepcopy(self.to_dict())

    def to_policy_profile(self, profile_id: str = "pack"):
        from agent_runtime.policy import PolicyMode, PolicyProfile, ToolPolicy

        mode_map = {
            "full_allow": PolicyMode.FULL_ALLOW,
            "ask": PolicyMode.ASK,
            "deny": PolicyMode.DENY,
        }
        mode = mode_map.get(self.mode.lower(), PolicyMode.FULL_ALLOW)
        return PolicyProfile(
            id=profile_id,
            mode=mode,
            tool_policy=ToolPolicy(
                all_registered=self.all_registered,
                allowed_tools=tuple(self.allowed_tools),
                denied_tools=tuple(self.denied_tools),
            ),
            denied_risk_classes=tuple(self.denied_risk_classes),
            denied_permissions=tuple(self.denied_permissions),
        )


@dataclass
class ToolPack:
    org_id: str
    name: str
    id: str = field(default_factory=new_tool_pack_id)
    version: str = "1"
    description: str = ""
    status: str = "active"
    enabled_tools: list[str] = field(default_factory=list)
    enabled_plugin_ids: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=_utcnow)
    updated_at: datetime = field(default_factory=_utcnow)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["created_at"] = self.created_at.isoformat()
        d["updated_at"] = self.updated_at.isoformat()
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ToolPack":
        return cls(
            id=str(data["id"]),
            org_id=str(data["org_id"]),
            name=str(data["name"]),
            version=str(data.get("version") or "1"),
            description=str(data.get("description") or ""),
            status=str(data.get("status") or "active"),
            enabled_tools=list(data.get("enabled_tools") or []),
            enabled_plugin_ids=list(data.get("enabled_plugin_ids") or []),
            created_at=datetime.fromisoformat(data["created_at"])
            if isinstance(data.get("created_at"), str)
            else data.get("created_at") or _utcnow(),
            updated_at=datetime.fromisoformat(data["updated_at"])
            if isinstance(data.get("updated_at"), str)
            else data.get("updated_at") or _utcnow(),
        )

    def snapshot(self) -> dict[str, Any]:
        return copy.deepcopy(self.to_dict())

    def allows_tool(self, tool_name: str) -> bool:
        if not self.enabled_tools and not self.enabled_plugin_ids:
            return True  # empty = all registered (dev default)
        return tool_name in self.enabled_tools


@dataclass
class Engagement:
    """Generic scope object — not a scanner."""

    org_id: str
    project_id: str
    name: str
    id: str = field(default_factory=new_engagement_id)
    version: str = "1"
    status: str = "active"
    assets: dict[str, list[str]] = field(
        default_factory=lambda: {"hosts": [], "cidrs": [], "domains": [], "urls": []}
    )
    exclusions: dict[str, list[str]] = field(
        default_factory=lambda: {"hosts": [], "domains": [], "urls": []}
    )
    ports: list[str] = field(default_factory=list)
    protocols: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=_utcnow)
    updated_at: datetime = field(default_factory=_utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "org_id": self.org_id,
            "project_id": self.project_id,
            "name": self.name,
            "version": self.version,
            "status": self.status,
            "assets": dict(self.assets),
            "exclusions": dict(self.exclusions),
            "ports": list(self.ports),
            "protocols": list(self.protocols),
            "metadata": dict(self.metadata),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Engagement":
        return cls(
            id=str(data["id"]),
            org_id=str(data["org_id"]),
            project_id=str(data["project_id"]),
            name=str(data["name"]),
            version=str(data.get("version") or "1"),
            status=str(data.get("status") or "active"),
            assets=dict(data.get("assets") or {}),
            exclusions=dict(data.get("exclusions") or {}),
            ports=list(data.get("ports") or []),
            protocols=list(data.get("protocols") or []),
            metadata=dict(data.get("metadata") or {}),
            created_at=datetime.fromisoformat(data["created_at"])
            if isinstance(data.get("created_at"), str)
            else data.get("created_at") or _utcnow(),
            updated_at=datetime.fromisoformat(data["updated_at"])
            if isinstance(data.get("updated_at"), str)
            else data.get("updated_at") or _utcnow(),
        )

    def snapshot(self) -> dict[str, Any]:
        return copy.deepcopy(self.to_dict())

    def to_scope_config(self):
        from agent_runtime.policy import ScopeConfig

        hosts = list(self.assets.get("hosts") or [])
        domains = list(self.assets.get("domains") or [])
        urls = list(self.assets.get("urls") or [])
        cidrs = list(self.assets.get("cidrs") or [])
        return ScopeConfig(
            hosts=tuple(hosts),
            domains=tuple(domains),
            urls=tuple(urls),
            cidrs=tuple(cidrs),
        )


@dataclass
class ProjectBindings:
    """Active pack references on a project."""

    project_id: str
    policy_pack_id: Optional[str] = None
    tool_pack_id: Optional[str] = None
    engagement_id: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TaskConfigSnapshot:
    """Immutable configuration frozen at task start."""

    policy_pack: Optional[dict[str, Any]] = None
    tool_pack: Optional[dict[str, Any]] = None
    engagement: Optional[dict[str, Any]] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "policy_pack": copy.deepcopy(self.policy_pack),
            "tool_pack": copy.deepcopy(self.tool_pack),
            "engagement": copy.deepcopy(self.engagement),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskConfigSnapshot":
        return cls(
            policy_pack=data.get("policy_pack"),
            tool_pack=data.get("tool_pack"),
            engagement=data.get("engagement"),
        )


class InMemoryPackStore:
    def __init__(self) -> None:
        self.policy_packs: dict[str, PolicyPack] = {}
        self.tool_packs: dict[str, ToolPack] = {}
        self.engagements: dict[str, Engagement] = {}
        self.bindings: dict[str, ProjectBindings] = {}

    def save_policy_pack(self, pack: PolicyPack) -> PolicyPack:
        self.policy_packs[pack.id] = pack
        return pack

    def get_policy_pack(self, pack_id: str) -> Optional[PolicyPack]:
        return self.policy_packs.get(pack_id)

    def save_tool_pack(self, pack: ToolPack) -> ToolPack:
        self.tool_packs[pack.id] = pack
        return pack

    def get_tool_pack(self, pack_id: str) -> Optional[ToolPack]:
        return self.tool_packs.get(pack_id)

    def save_engagement(self, eng: Engagement) -> Engagement:
        self.engagements[eng.id] = eng
        return eng

    def get_engagement(self, eng_id: str) -> Optional[Engagement]:
        return self.engagements.get(eng_id)

    def set_bindings(self, b: ProjectBindings) -> ProjectBindings:
        self.bindings[b.project_id] = b
        return b

    def get_bindings(self, project_id: str) -> Optional[ProjectBindings]:
        return self.bindings.get(project_id)

    def build_task_snapshot(self, project_id: str) -> TaskConfigSnapshot:
        b = self.get_bindings(project_id)
        snap = TaskConfigSnapshot()
        if not b:
            return snap
        if b.policy_pack_id and b.policy_pack_id in self.policy_packs:
            snap.policy_pack = self.policy_packs[b.policy_pack_id].snapshot()
        if b.tool_pack_id and b.tool_pack_id in self.tool_packs:
            snap.tool_pack = self.tool_packs[b.tool_pack_id].snapshot()
        if b.engagement_id and b.engagement_id in self.engagements:
            snap.engagement = self.engagements[b.engagement_id].snapshot()
        return snap
