"""Platform store — org/project/principal/membership (Phase 7.1)."""

from __future__ import annotations

import json
import sqlite3
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from agent_runtime.platform.models import (
    EntityStatus,
    Organization,
    OrgMembership,
    Principal,
    Project,
    ProjectMembership,
)


class PlatformStore(ABC):
    @abstractmethod
    def create_org(self, org: Organization) -> Organization: ...

    @abstractmethod
    def get_org(self, org_id: str) -> Optional[Organization]: ...

    @abstractmethod
    def list_orgs(self) -> list[Organization]: ...

    @abstractmethod
    def create_project(self, project: Project) -> Project: ...

    @abstractmethod
    def get_project(self, project_id: str, *, org_id: Optional[str] = None) -> Optional[Project]:
        """If org_id set, only return when project belongs to that org (isolation)."""
        ...

    @abstractmethod
    def list_projects(self, org_id: str) -> list[Project]: ...

    @abstractmethod
    def update_project(self, project: Project) -> Project: ...

    @abstractmethod
    def create_principal(self, principal: Principal) -> Principal: ...

    @abstractmethod
    def get_principal(self, principal_id: str) -> Optional[Principal]: ...

    @abstractmethod
    def add_org_membership(self, m: OrgMembership) -> OrgMembership: ...

    @abstractmethod
    def list_org_memberships(self, org_id: str) -> list[OrgMembership]: ...

    @abstractmethod
    def get_org_membership(self, org_id: str, principal_id: str) -> Optional[OrgMembership]: ...

    @abstractmethod
    def add_project_membership(self, m: ProjectMembership) -> ProjectMembership: ...

    @abstractmethod
    def list_project_memberships(self, project_id: str) -> list[ProjectMembership]: ...

    @abstractmethod
    def get_project_membership(
        self, project_id: str, principal_id: str
    ) -> Optional[ProjectMembership]: ...


class InMemoryPlatformStore(PlatformStore):
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.orgs: dict[str, Organization] = {}
        self.projects: dict[str, Project] = {}
        self.principals: dict[str, Principal] = {}
        self.org_members: dict[tuple[str, str], OrgMembership] = {}
        self.proj_members: dict[tuple[str, str], ProjectMembership] = {}

    def create_org(self, org: Organization) -> Organization:
        with self._lock:
            if org.id in self.orgs:
                raise ValueError("org exists")
            self.orgs[org.id] = org
            return org

    def get_org(self, org_id: str) -> Optional[Organization]:
        with self._lock:
            o = self.orgs.get(org_id)
            return Organization.from_dict(o.to_dict()) if o else None

    def list_orgs(self) -> list[Organization]:
        with self._lock:
            return [Organization.from_dict(o.to_dict()) for o in self.orgs.values()]

    def create_project(self, project: Project) -> Project:
        with self._lock:
            if project.org_id not in self.orgs:
                raise KeyError("org not found")
            if project.id in self.projects:
                raise ValueError("project exists")
            self.projects[project.id] = project
            return project

    def get_project(self, project_id: str, *, org_id: Optional[str] = None) -> Optional[Project]:
        with self._lock:
            p = self.projects.get(project_id)
            if not p:
                return None
            if org_id is not None and p.org_id != org_id:
                return None  # not_found semantics
            return Project.from_dict(p.to_dict())

    def list_projects(self, org_id: str) -> list[Project]:
        with self._lock:
            return [
                Project.from_dict(p.to_dict())
                for p in self.projects.values()
                if p.org_id == org_id
            ]

    def update_project(self, project: Project) -> Project:
        with self._lock:
            if project.id not in self.projects:
                raise KeyError("project not found")
            existing = self.projects[project.id]
            if existing.org_id != project.org_id:
                raise ValueError("org_id immutable")
            self.projects[project.id] = project
            return project

    def create_principal(self, principal: Principal) -> Principal:
        with self._lock:
            if principal.id in self.principals:
                raise ValueError("principal exists")
            self.principals[principal.id] = principal
            return principal

    def get_principal(self, principal_id: str) -> Optional[Principal]:
        with self._lock:
            p = self.principals.get(principal_id)
            return Principal.from_dict(p.to_dict()) if p else None

    def add_org_membership(self, m: OrgMembership) -> OrgMembership:
        with self._lock:
            if m.org_id not in self.orgs or m.principal_id not in self.principals:
                raise KeyError("org or principal not found")
            self.org_members[(m.org_id, m.principal_id)] = m
            return m

    def list_org_memberships(self, org_id: str) -> list[OrgMembership]:
        with self._lock:
            return [
                OrgMembership.from_dict(x.to_dict())
                for (oid, _), x in self.org_members.items()
                if oid == org_id
            ]

    def get_org_membership(self, org_id: str, principal_id: str) -> Optional[OrgMembership]:
        with self._lock:
            m = self.org_members.get((org_id, principal_id))
            return OrgMembership.from_dict(m.to_dict()) if m else None

    def add_project_membership(self, m: ProjectMembership) -> ProjectMembership:
        with self._lock:
            if m.project_id not in self.projects or m.principal_id not in self.principals:
                raise KeyError("project or principal not found")
            self.proj_members[(m.project_id, m.principal_id)] = m
            return m

    def list_project_memberships(self, project_id: str) -> list[ProjectMembership]:
        with self._lock:
            return [
                ProjectMembership.from_dict(x.to_dict())
                for (pid, _), x in self.proj_members.items()
                if pid == project_id
            ]

    def get_project_membership(
        self, project_id: str, principal_id: str
    ) -> Optional[ProjectMembership]:
        with self._lock:
            m = self.proj_members.get((project_id, principal_id))
            return ProjectMembership.from_dict(m.to_dict()) if m else None


class SqlitePlatformStore(PlatformStore):
    def __init__(self, path: str | Path):
        self.path = str(path)
        self._lock = threading.RLock()
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS organizations (
                    id TEXT PRIMARY KEY, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY, org_id TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS principals (
                    id TEXT PRIMARY KEY, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS org_memberships (
                    org_id TEXT NOT NULL, principal_id TEXT NOT NULL,
                    payload TEXT NOT NULL, PRIMARY KEY (org_id, principal_id)
                );
                CREATE TABLE IF NOT EXISTS project_memberships (
                    project_id TEXT NOT NULL, principal_id TEXT NOT NULL,
                    payload TEXT NOT NULL, PRIMARY KEY (project_id, principal_id)
                );
                """
            )
            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def create_org(self, org: Organization) -> Organization:
        with self._lock:
            with self._connect() as conn:
                try:
                    conn.execute(
                        "INSERT INTO organizations (id, payload) VALUES (?, ?)",
                        (org.id, json.dumps(org.to_dict())),
                    )
                    conn.commit()
                except sqlite3.IntegrityError as e:
                    raise ValueError("org exists") from e
            return org

    def get_org(self, org_id: str) -> Optional[Organization]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT payload FROM organizations WHERE id = ?", (org_id,)
                ).fetchone()
            return Organization.from_dict(json.loads(row[0])) if row else None

    def list_orgs(self) -> list[Organization]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute("SELECT payload FROM organizations").fetchall()
            return [Organization.from_dict(json.loads(r[0])) for r in rows]

    def create_project(self, project: Project) -> Project:
        with self._lock:
            if not self.get_org(project.org_id):
                raise KeyError("org not found")
            with self._connect() as conn:
                try:
                    conn.execute(
                        "INSERT INTO projects (id, org_id, payload) VALUES (?, ?, ?)",
                        (project.id, project.org_id, json.dumps(project.to_dict())),
                    )
                    conn.commit()
                except sqlite3.IntegrityError as e:
                    raise ValueError("project exists") from e
            return project

    def get_project(self, project_id: str, *, org_id: Optional[str] = None) -> Optional[Project]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT org_id, payload FROM projects WHERE id = ?", (project_id,)
                ).fetchone()
            if not row:
                return None
            if org_id is not None and row[0] != org_id:
                return None
            return Project.from_dict(json.loads(row[1]))

    def list_projects(self, org_id: str) -> list[Project]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT payload FROM projects WHERE org_id = ?", (org_id,)
                ).fetchall()
            return [Project.from_dict(json.loads(r[0])) for r in rows]

    def update_project(self, project: Project) -> Project:
        with self._lock:
            existing = self.get_project(project.id)
            if not existing:
                raise KeyError("project not found")
            if existing.org_id != project.org_id:
                raise ValueError("org_id immutable")
            with self._connect() as conn:
                conn.execute(
                    "UPDATE projects SET payload = ? WHERE id = ?",
                    (json.dumps(project.to_dict()), project.id),
                )
                conn.commit()
            return project

    def create_principal(self, principal: Principal) -> Principal:
        with self._lock:
            with self._connect() as conn:
                try:
                    conn.execute(
                        "INSERT INTO principals (id, payload) VALUES (?, ?)",
                        (principal.id, json.dumps(principal.to_dict())),
                    )
                    conn.commit()
                except sqlite3.IntegrityError as e:
                    raise ValueError("principal exists") from e
            return principal

    def get_principal(self, principal_id: str) -> Optional[Principal]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT payload FROM principals WHERE id = ?", (principal_id,)
                ).fetchone()
            return Principal.from_dict(json.loads(row[0])) if row else None

    def add_org_membership(self, m: OrgMembership) -> OrgMembership:
        with self._lock:
            if not self.get_org(m.org_id) or not self.get_principal(m.principal_id):
                raise KeyError("org or principal not found")
            with self._connect() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO org_memberships (org_id, principal_id, payload) VALUES (?, ?, ?)",
                    (m.org_id, m.principal_id, json.dumps(m.to_dict())),
                )
                conn.commit()
            return m

    def list_org_memberships(self, org_id: str) -> list[OrgMembership]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT payload FROM org_memberships WHERE org_id = ?", (org_id,)
                ).fetchall()
            return [OrgMembership.from_dict(json.loads(r[0])) for r in rows]

    def get_org_membership(self, org_id: str, principal_id: str) -> Optional[OrgMembership]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT payload FROM org_memberships WHERE org_id = ? AND principal_id = ?",
                    (org_id, principal_id),
                ).fetchone()
            return OrgMembership.from_dict(json.loads(row[0])) if row else None

    def add_project_membership(self, m: ProjectMembership) -> ProjectMembership:
        with self._lock:
            if not self.get_project(m.project_id) or not self.get_principal(m.principal_id):
                raise KeyError("project or principal not found")
            with self._connect() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO project_memberships (project_id, principal_id, payload) VALUES (?, ?, ?)",
                    (m.project_id, m.principal_id, json.dumps(m.to_dict())),
                )
                conn.commit()
            return m

    def list_project_memberships(self, project_id: str) -> list[ProjectMembership]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT payload FROM project_memberships WHERE project_id = ?",
                    (project_id,),
                ).fetchall()
            return [ProjectMembership.from_dict(json.loads(r[0])) for r in rows]

    def get_project_membership(
        self, project_id: str, principal_id: str
    ) -> Optional[ProjectMembership]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT payload FROM project_memberships WHERE project_id = ? AND principal_id = ?",
                    (project_id, principal_id),
                ).fetchone()
            return ProjectMembership.from_dict(json.loads(row[0])) if row else None
