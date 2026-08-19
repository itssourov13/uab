"""Platform domain models — Org / Project / Principal / Membership (Phase 7.1)."""

from __future__ import annotations

import enum
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_org_id() -> str:
    return f"org_{uuid.uuid4().hex[:12]}"


def new_project_id() -> str:
    return f"proj_{uuid.uuid4().hex[:12]}"


def new_principal_id() -> str:
    return f"prin_{uuid.uuid4().hex[:12]}"


class EntityStatus(str, enum.Enum):
    ACTIVE = "active"
    DISABLED = "disabled"
    ARCHIVED = "archived"


@dataclass
class Organization:
    name: str
    id: str = field(default_factory=new_org_id)
    status: EntityStatus = EntityStatus.ACTIVE
    created_at: datetime = field(default_factory=_utcnow)
    updated_at: datetime = field(default_factory=_utcnow)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Organization":
        st = data.get("status", "active")
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            status=st if isinstance(st, EntityStatus) else EntityStatus(str(st)),
            created_at=datetime.fromisoformat(data["created_at"])
            if isinstance(data.get("created_at"), str)
            else data.get("created_at") or _utcnow(),
            updated_at=datetime.fromisoformat(data["updated_at"])
            if isinstance(data.get("updated_at"), str)
            else data.get("updated_at") or _utcnow(),
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass
class Project:
    org_id: str
    name: str
    id: str = field(default_factory=new_project_id)
    status: EntityStatus = EntityStatus.ACTIVE
    created_at: datetime = field(default_factory=_utcnow)
    updated_at: datetime = field(default_factory=_utcnow)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "org_id": self.org_id,
            "name": self.name,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Project":
        st = data.get("status", "active")
        return cls(
            id=str(data["id"]),
            org_id=str(data["org_id"]),
            name=str(data["name"]),
            status=st if isinstance(st, EntityStatus) else EntityStatus(str(st)),
            created_at=datetime.fromisoformat(data["created_at"])
            if isinstance(data.get("created_at"), str)
            else data.get("created_at") or _utcnow(),
            updated_at=datetime.fromisoformat(data["updated_at"])
            if isinstance(data.get("updated_at"), str)
            else data.get("updated_at") or _utcnow(),
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass
class Principal:
    """Minimal identity for membership (RBAC in 7.2)."""

    display_name: str = ""
    id: str = field(default_factory=new_principal_id)
    status: EntityStatus = EntityStatus.ACTIVE
    created_at: datetime = field(default_factory=_utcnow)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "display_name": self.display_name,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Principal":
        st = data.get("status", "active")
        return cls(
            id=str(data["id"]),
            display_name=str(data.get("display_name") or ""),
            status=st if isinstance(st, EntityStatus) else EntityStatus(str(st)),
            created_at=datetime.fromisoformat(data["created_at"])
            if isinstance(data.get("created_at"), str)
            else data.get("created_at") or _utcnow(),
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass
class OrgMembership:
    org_id: str
    principal_id: str
    status: EntityStatus = EntityStatus.ACTIVE
    created_at: datetime = field(default_factory=_utcnow)
    # role reserved for 7.2
    role_hint: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "org_id": self.org_id,
            "principal_id": self.principal_id,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "role_hint": self.role_hint,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "OrgMembership":
        st = data.get("status", "active")
        return cls(
            org_id=str(data["org_id"]),
            principal_id=str(data["principal_id"]),
            status=st if isinstance(st, EntityStatus) else EntityStatus(str(st)),
            created_at=datetime.fromisoformat(data["created_at"])
            if isinstance(data.get("created_at"), str)
            else data.get("created_at") or _utcnow(),
            role_hint=data.get("role_hint"),
        )


@dataclass
class ProjectMembership:
    project_id: str
    principal_id: str
    status: EntityStatus = EntityStatus.ACTIVE
    created_at: datetime = field(default_factory=_utcnow)
    role_hint: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "principal_id": self.principal_id,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "role_hint": self.role_hint,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProjectMembership":
        st = data.get("status", "active")
        return cls(
            project_id=str(data["project_id"]),
            principal_id=str(data["principal_id"]),
            status=st if isinstance(st, EntityStatus) else EntityStatus(str(st)),
            created_at=datetime.fromisoformat(data["created_at"])
            if isinstance(data.get("created_at"), str)
            else data.get("created_at") or _utcnow(),
            role_hint=data.get("role_hint"),
        )


@dataclass(frozen=True)
class ProjectContext:
    """Trusted server-side context — never trust client project_id alone for authz."""

    org_id: str
    project_id: str
    principal_id: Optional[str] = None
