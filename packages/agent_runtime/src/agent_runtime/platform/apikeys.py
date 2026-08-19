"""API keys + service identities (Phase 7.2)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_service_id() -> str:
    return f"svc_{uuid.uuid4().hex[:12]}"


def new_key_id() -> str:
    return f"key_{uuid.uuid4().hex[:12]}"


def hash_api_key(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    """Returns (key_id, prefix, full_secret). Secret shown once."""
    key_id = new_key_id()
    body = secrets.token_urlsafe(32)
    full = f"uab_{key_id}_{body}"
    prefix = full[:16]
    return key_id, prefix, full


@dataclass
class ServiceIdentity:
    org_id: str
    name: str
    id: str = field(default_factory=new_service_id)
    project_id: Optional[str] = None
    status: str = "active"
    created_at: datetime = field(default_factory=_utcnow)
    # principal_id linked so RBAC membership applies
    principal_id: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "org_id": self.org_id,
            "project_id": self.project_id,
            "name": self.name,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "principal_id": self.principal_id,
        }


@dataclass
class APIKeyRecord:
    id: str
    service_identity_id: str
    key_prefix: str
    key_hash: str
    org_id: str
    project_id: Optional[str] = None
    permissions: list[str] = field(default_factory=list)
    status: str = "active"
    created_at: datetime = field(default_factory=_utcnow)
    revoked_at: Optional[datetime] = None

    def to_dict(self) -> dict[str, Any]:
        """Never includes raw key."""
        return {
            "id": self.id,
            "service_identity_id": self.service_identity_id,
            "key_prefix": self.key_prefix,
            "org_id": self.org_id,
            "project_id": self.project_id,
            "permissions": list(self.permissions),
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "revoked_at": self.revoked_at.isoformat() if self.revoked_at else None,
        }


class InMemoryAPIKeyStore:
    def __init__(self) -> None:
        self.services: dict[str, ServiceIdentity] = {}
        self.keys: dict[str, APIKeyRecord] = {}
        self._hash_index: dict[str, str] = {}  # hash -> key_id

    def create_service(self, svc: ServiceIdentity) -> ServiceIdentity:
        self.services[svc.id] = svc
        return svc

    def get_service(self, service_id: str) -> Optional[ServiceIdentity]:
        return self.services.get(service_id)

    def create_key(self, rec: APIKeyRecord) -> APIKeyRecord:
        self.keys[rec.id] = rec
        self._hash_index[rec.key_hash] = rec.id
        return rec

    def get_key(self, key_id: str) -> Optional[APIKeyRecord]:
        return self.keys.get(key_id)

    def find_by_raw(self, raw: str) -> Optional[APIKeyRecord]:
        h = hash_api_key(raw)
        kid = self._hash_index.get(h)
        if not kid:
            return None
        rec = self.keys.get(kid)
        if not rec or rec.status != "active":
            return None
        return rec

    def revoke(self, key_id: str) -> Optional[APIKeyRecord]:
        rec = self.keys.get(key_id)
        if not rec:
            return None
        rec.status = "revoked"
        rec.revoked_at = _utcnow()
        return rec
