"""Phase 7.2: RBAC + API keys."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agent_runtime.api import RuntimeHub, create_control_app
from agent_runtime.brain.base import AssistantTurn, BrainBackend
from agent_runtime.executor import ToolExecutor
from agent_runtime.platform import (
    BUILTIN_ROLES,
    InMemoryAPIKeyStore,
    InMemoryPlatformStore,
    Organization,
    OrgMembership,
    Principal,
    Project,
    ProjectMembership,
    RbacEngine,
    ServiceIdentity,
    generate_api_key,
    hash_api_key,
)
from agent_runtime.platform.apikeys import APIKeyRecord
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import PolicyEngine, PolicyMode, PolicyProfile, ToolPolicy
from agent_runtime.tasks import Task
from agent_runtime.tools import ToolRegistry


class B(BrainBackend):
    async def complete(self, messages, **kw):
        return AssistantTurn(content="ok", finish_reason="stop")


def _world():
    pstore = InMemoryPlatformStore()
    org = pstore.create_org(Organization(name="Org"))
    proj = pstore.create_project(Project(org_id=org.id, name="P"))
    roles = {}
    for name in ("owner", "admin", "operator", "approver", "viewer", "auditor"):
        pr = pstore.create_principal(Principal(display_name=name))
        pstore.add_org_membership(OrgMembership(org_id=org.id, principal_id=pr.id, role_hint=name))
        pstore.add_project_membership(
            ProjectMembership(project_id=proj.id, principal_id=pr.id, role_hint=name)
        )
        roles[name] = pr.id
    rbac = RbacEngine(pstore)
    return pstore, org, proj, roles, rbac


def test_builtin_matrix():
    assert "task:start" in BUILTIN_ROLES["operator"]
    assert "task:start" not in BUILTIN_ROLES["viewer"]
    assert "approval:resolve" in BUILTIN_ROLES["approver"]
    assert "approval:resolve" not in BUILTIN_ROLES["operator"]
    assert "apikey:create" in BUILTIN_ROLES["admin"]


def test_rbac_operator_vs_viewer():
    pstore, org, proj, roles, rbac = _world()
    assert rbac.authorize(
        principal_id=roles["operator"], permission="task:start", org_id=org.id, project_id=proj.id
    ).allowed
    assert not rbac.authorize(
        principal_id=roles["viewer"], permission="task:start", org_id=org.id, project_id=proj.id
    ).allowed


def test_cross_project_deny():
    pstore, org, proj, roles, rbac = _world()
    other = pstore.create_project(Project(org_id=org.id, name="Other"))
    d = rbac.authorize(
        principal_id=roles["operator"],
        permission="task:start",
        org_id=org.id,
        project_id=other.id,
    )
    assert not d.allowed


def test_api_key_hash_and_revoke():
    store = InMemoryAPIKeyStore()
    kid, prefix, secret = generate_api_key()
    h = hash_api_key(secret)
    assert secret not in h
    svc = store.create_service(ServiceIdentity(org_id="org_x", name="bot", principal_id="prin_x"))
    rec = store.create_key(
        APIKeyRecord(
            id=kid,
            service_identity_id=svc.id,
            key_prefix=prefix,
            key_hash=h,
            org_id="org_x",
            permissions=["task:read"],
        )
    )
    assert store.find_by_raw(secret) is not None
    store.revoke(kid)
    assert store.find_by_raw(secret) is None
    assert secret not in str(rec.to_dict())
    assert "key_hash" not in rec.to_dict()


def test_control_api_viewer_cannot_start():
    pstore, org, proj, roles, rbac = _world()
    reg = ToolRegistry()
    register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    hub = RuntimeHub(
        registry=reg, policy=policy, executor=ToolExecutor(reg, policy), brain=B(),
        task_store=__import__("agent_runtime.tasks", fromlist=["InMemoryTaskStore"]).InMemoryTaskStore(),
    )
    # map tokens to principals
    pmap = {f"tok_{k}": v for k, v in roles.items()}
    app = create_control_app(
        hub,
        api_token=None,
        platform_store=pstore,
        rbac_engine=rbac,
        principal_map=pmap,
        require_auth_non_loopback=False,
    )
    c = TestClient(app)
    # create task with project under operator
    task = hub.create_task(goal="g")
    # attach project ids on task
    t = hub.get_task(task.id)
    t.project_id = proj.id
    t.org_id = org.id
    hub.task_store.update(t)
    # viewer start denied
    r = c.post(
        f"/agent/v1/tasks/{task.id}/start",
        headers={"Authorization": "Bearer tok_viewer"},
    )
    assert r.status_code in (403, 401)
    # operator can start (may race async but authz passes)
    r2 = c.post(
        f"/agent/v1/tasks/{task.id}/start",
        headers={"Authorization": "Bearer tok_operator"},
    )
    assert r2.status_code != 403


def test_rbac_does_not_bypass_policy_deny():
    """Operator + FULL_ALLOW still needs PolicyEngine — DENY blocks tools."""
    from agent_runtime.executor import ToolExecutor

    pstore, org, proj, roles, rbac = _world()
    assert rbac.authorize(
        principal_id=roles["operator"], permission="task:start", org_id=org.id, project_id=proj.id
    ).allowed
    reg = ToolRegistry()
    register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.DENY, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    import asyncio

    async def _run():
        return await ex.execute(tool_name="echo", arguments={"text": "x"})

    r = asyncio.run(_run())
    assert r.status.value == "denied"


def test_can_assign_role():
    rbac = RbacEngine(InMemoryPlatformStore())
    assert rbac.can_assign_role(["owner"], "admin")
    assert not rbac.can_assign_role(["viewer"], "owner")
    assert rbac.can_assign_role(["admin"], "operator")
    assert not rbac.can_assign_role(["admin"], "owner")
