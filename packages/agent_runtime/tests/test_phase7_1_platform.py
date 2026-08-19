"""Phase 7.1: Organization / Project / membership / project-scoped tasks."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agent_runtime.api import RuntimeHub, create_control_app
from agent_runtime.brain.base import AssistantTurn, BrainBackend
from agent_runtime.executor import ToolExecutor
from agent_runtime.platform import (
    InMemoryPlatformStore,
    Organization,
    OrgMembership,
    Principal,
    Project,
    ProjectMembership,
    SqlitePlatformStore,
)
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import PolicyEngine, PolicyMode, PolicyProfile, ToolPolicy
from agent_runtime.tasks import InMemoryTaskStore, Task, SqliteTaskStore
from agent_runtime.tools import ToolRegistry


class B(BrainBackend):
    async def complete(self, messages, **kw):
        return AssistantTurn(content="ok", finish_reason="stop")


def test_org_project_sqlite(tmp_path):
    store = SqlitePlatformStore(tmp_path / "p.db")
    org = store.create_org(Organization(name="Acme"))
    assert org.id.startswith("org_")
    proj = store.create_project(Project(org_id=org.id, name="Eng"))
    assert proj.id.startswith("proj_")
    assert store.get_project(proj.id, org_id=org.id) is not None
    assert store.get_project(proj.id, org_id="org_other") is None
    assert store.list_projects(org.id)[0].name == "Eng"


def test_membership_foundation(tmp_path):
    store = SqlitePlatformStore(tmp_path / "p.db")
    org = store.create_org(Organization(name="O"))
    prin = store.create_principal(Principal(display_name="Alice"))
    store.add_org_membership(OrgMembership(org_id=org.id, principal_id=prin.id))
    proj = store.create_project(Project(org_id=org.id, name="P"))
    store.add_project_membership(ProjectMembership(project_id=proj.id, principal_id=prin.id))
    assert store.get_org_membership(org.id, prin.id) is not None
    assert store.get_project_membership(proj.id, prin.id) is not None


def test_cross_project_task_isolation(tmp_path):
    tasks = SqliteTaskStore(tmp_path / "t.db")
    a = tasks.create(Task(goal="A", project_id="proj_a", org_id="org_1"))
    b = tasks.create(Task(goal="B", project_id="proj_b", org_id="org_1"))
    assert tasks.get_for_project(a.id, "proj_a") is not None
    assert tasks.get_for_project(a.id, "proj_b") is None
    assert tasks.get_for_project(b.id, "proj_a") is None
    listed = tasks.list(project_id="proj_a")
    assert len(listed) == 1 and listed[0].id == a.id


def test_control_api_orgs_projects():
    reg = ToolRegistry()
    register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    hub = RuntimeHub(registry=reg, policy=policy, executor=ex, brain=B())
    pstore = InMemoryPlatformStore()
    app = create_control_app(hub, platform_store=pstore)
    c = TestClient(app)
    r = c.post("/agent/v1/orgs", json={"name": "Org1"})
    assert r.status_code == 200
    oid = r.json()["id"]
    r2 = c.post(f"/agent/v1/orgs/{oid}/projects", json={"name": "P1"})
    assert r2.status_code == 200
    pid = r2.json()["id"]
    assert c.get(f"/agent/v1/projects/{pid}").status_code == 200
    assert c.get(f"/agent/v1/projects/{pid}", params={"org_id": "org_nope"}).status_code == 404
    assert c.get(f"/agent/v1/orgs/{oid}/projects").json()[0]["id"] == pid


def test_org_isolation_list():
    store = InMemoryPlatformStore()
    o1 = store.create_org(Organization(name="1"))
    o2 = store.create_org(Organization(name="2"))
    store.create_project(Project(org_id=o1.id, name="only1"))
    assert store.list_projects(o2.id) == []
