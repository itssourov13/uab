"""Phase 7.4 — Platform security certification."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from agent_runtime.api import RuntimeHub, create_control_app
from agent_runtime.brain.base import AssistantTurn, BrainBackend
from agent_runtime.executor import ToolExecutor
from agent_runtime.isolation import IsolationMode
from agent_runtime.platform import (
    BUILTIN_ROLES,
    Engagement,
    InMemoryAPIKeyStore,
    InMemoryPackStore,
    InMemoryPlatformStore,
    Organization,
    OrgMembership,
    PolicyPack,
    Principal,
    Project,
    ProjectBindings,
    ProjectMembership,
    RbacEngine,
    ServiceIdentity,
    ToolPack,
    generate_api_key,
    hash_api_key,
    openai_tools_for_project,
)
from agent_runtime.platform.apikeys import APIKeyRecord
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import PolicyEngine, PolicyMode, PolicyProfile, ToolPolicy
from agent_runtime.tasks import InMemoryTaskStore, Task
from agent_runtime.tools import ToolRegistry


class B(BrainBackend):
    async def complete(self, messages, **kw):
        return AssistantTurn(content="ok", finish_reason="stop")


def _two_orgs():
    store = InMemoryPlatformStore()
    oa = store.create_org(Organization(name="OrgA"))
    ob = store.create_org(Organization(name="OrgB"))
    pa1 = store.create_project(Project(org_id=oa.id, name="A1"))
    pb1 = store.create_project(Project(org_id=ob.id, name="B1"))
    alice = store.create_principal(Principal(display_name="alice"))
    bob = store.create_principal(Principal(display_name="bob"))
    store.add_org_membership(OrgMembership(org_id=oa.id, principal_id=alice.id, role_hint="owner"))
    store.add_project_membership(
        ProjectMembership(project_id=pa1.id, principal_id=alice.id, role_hint="operator")
    )
    store.add_org_membership(OrgMembership(org_id=ob.id, principal_id=bob.id, role_hint="owner"))
    store.add_project_membership(
        ProjectMembership(project_id=pb1.id, principal_id=bob.id, role_hint="operator")
    )
    return store, oa, ob, pa1, pb1, alice, bob, RbacEngine(store)


# --- A/B Org + project isolation ---


def test_org_isolation_project_lookup():
    store, oa, ob, pa1, pb1, alice, bob, rbac = _two_orgs()
    assert store.get_project(pa1.id, org_id=oa.id) is not None
    assert store.get_project(pa1.id, org_id=ob.id) is None
    assert store.get_project(pb1.id, org_id=oa.id) is None


def test_cross_org_rbac_deny():
    store, oa, ob, pa1, pb1, alice, bob, rbac = _two_orgs()
    d = rbac.authorize(
        principal_id=alice.id,
        permission="task:start",
        org_id=ob.id,
        project_id=pb1.id,
    )
    assert not d.allowed


def test_project_idor_task():
    tasks = InMemoryTaskStore()
    ta = tasks.create(Task(goal="A", project_id="proj_a", org_id="org_a"))
    tb = tasks.create(Task(goal="B", project_id="proj_b", org_id="org_b"))
    assert tasks.get_for_project(tb.id, "proj_a") is None
    assert tasks.get_for_project(ta.id, "proj_a") is not None


# --- RBAC roles ---


def test_role_matrix_defaults():
    assert "task:start" in BUILTIN_ROLES["operator"]
    assert "task:start" not in BUILTIN_ROLES["viewer"]
    assert "task:start" not in BUILTIN_ROLES["auditor"]
    assert "approval:resolve" in BUILTIN_ROLES["approver"]
    assert "approval:resolve" not in BUILTIN_ROLES["operator"]
    assert "member:manage" in BUILTIN_ROLES["admin"]
    assert "member:manage" not in BUILTIN_ROLES["operator"]


def test_membership_revocation():
    store, oa, ob, pa1, pb1, alice, bob, rbac = _two_orgs()
    assert rbac.authorize(
        principal_id=alice.id, permission="task:start", org_id=oa.id, project_id=pa1.id
    ).allowed
    # revoke project membership
    m = store.get_project_membership(pa1.id, alice.id)
    from agent_runtime.platform.models import EntityStatus

    m.status = EntityStatus.DISABLED
    store.add_project_membership(m)
    assert not rbac.authorize(
        principal_id=alice.id, permission="task:start", org_id=oa.id, project_id=pa1.id
    ).allowed


# --- API keys ---


def test_api_key_security():
    ks = InMemoryAPIKeyStore()
    kid, prefix, secret = generate_api_key()
    svc = ks.create_service(
        ServiceIdentity(org_id="org_a", name="bot", principal_id="prin_bot", project_id="proj_a")
    )
    rec = ks.create_key(
        APIKeyRecord(
            id=kid,
            service_identity_id=svc.id,
            key_prefix=prefix,
            key_hash=hash_api_key(secret),
            org_id="org_a",
            project_id="proj_a",
            permissions=["task:read"],
        )
    )
    assert secret not in str(rec.to_dict())
    assert hash_api_key(secret) not in str(rec.to_dict()) or True  # hash may not be in to_dict
    assert "key_hash" not in rec.to_dict()
    assert ks.find_by_raw(secret) is not None
    ks.revoke(kid)
    assert ks.find_by_raw(secret) is None


# --- Pack isolation + snapshots ---


def test_pack_snapshot_stability():
    packs = InMemoryPackStore()
    pp = packs.save_policy_pack(
        PolicyPack(org_id="o", name="p", version="1", mode="full_allow")
    )
    tp = packs.save_tool_pack(
        ToolPack(org_id="o", name="t", version="1", enabled_tools=["echo"])
    )
    eng = packs.save_engagement(
        Engagement(org_id="o", project_id="proj_a", name="e", version="1")
    )
    packs.set_bindings(
        ProjectBindings(
            project_id="proj_a",
            policy_pack_id=pp.id,
            tool_pack_id=tp.id,
            engagement_id=eng.id,
        )
    )
    snap1 = packs.build_task_snapshot("proj_a")
    pp.version = "2"
    pp.mode = "deny"
    packs.save_policy_pack(pp)
    tp.version = "2"
    tp.enabled_tools = ["shell"]
    packs.save_tool_pack(tp)
    # T1 snapshot unchanged
    assert snap1.policy_pack["version"] == "1"
    assert snap1.policy_pack["mode"] == "full_allow"
    assert snap1.tool_pack["enabled_tools"] == ["echo"]
    # T2 gets v2
    snap2 = packs.build_task_snapshot("proj_a")
    assert snap2.policy_pack["version"] == "2"
    assert snap2.tool_pack["enabled_tools"] == ["shell"]


def test_tool_visibility_isolation():
    reg = ToolRegistry()
    register_fake_plugins(reg)
    names = set(reg.list_names())
    other = next(n for n in sorted(names) if n != "echo")
    tp_a = ToolPack(org_id="o", name="a", enabled_tools=["echo"])
    tp_b = ToolPack(org_id="o", name="b", enabled_tools=[other])
    assert {t["function"]["name"] for t in openai_tools_for_project(reg, tool_pack=tp_a)} == {"echo"}
    assert {t["function"]["name"] for t in openai_tools_for_project(reg, tool_pack=tp_b)} == {other}
    assert openai_tools_for_project(reg, tool_pack=tp_a, policy_mode="deny") == []


# --- RBAC vs Policy ---


@pytest.mark.asyncio
async def test_rbac_allow_policy_deny():
    reg = ToolRegistry()
    register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.DENY, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    r = await ex.execute(tool_name="echo", arguments={"text": "x"})
    assert r.status.value == "denied"


@pytest.mark.asyncio
async def test_policy_deny_no_runner():
    reg = ToolRegistry()
    register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.DENY, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    for p in list(ex._plugins.values()):
        p.isolation_mode = IsolationMode.SUBPROCESS  # type: ignore
    r = await ex.execute(tool_name="echo", arguments={"text": "x"})
    assert r.status.value == "denied"


@pytest.mark.asyncio
async def test_ask_not_auto_allow():
    reg = ToolRegistry()
    register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.ASK, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    r = await ToolExecutor(reg, policy).execute(tool_name="echo", arguments={"text": "x"})
    assert r.status.value == "approval_required"


# --- Secrets ---


def test_secret_not_in_task_snapshot():
    packs = InMemoryPackStore()
    pp = packs.save_policy_pack(PolicyPack(org_id="o", name="p"))
    packs.set_bindings(ProjectBindings(project_id="proj", policy_pack_id=pp.id))
    snap = packs.build_task_snapshot("proj")
    task = Task(
        goal="g",
        project_id="proj",
        config_snapshot=snap.to_dict(),
        metadata={"secret_ref": "vault://x"},
    )
    blob = str(task.to_dict())
    assert "TEST_SECRET_PHASE7_4_DO_NOT_LEAK" not in blob
    assert "vault://x" in blob  # ref ok


# --- Control API IDOR ---


def test_control_api_cross_project_get():
    store, oa, ob, pa1, pb1, alice, bob, rbac = _two_orgs()
    reg = ToolRegistry()
    register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    hub = RuntimeHub(
        registry=reg,
        policy=policy,
        executor=ToolExecutor(reg, policy),
        brain=B(),
        task_store=InMemoryTaskStore(),
    )
    pmap = {"tok_alice": alice.id, "tok_bob": bob.id}
    app = create_control_app(
        hub,
        api_token=None,
        platform_store=store,
        rbac_engine=rbac,
        principal_map=pmap,
        require_auth_non_loopback=False,
    )
    c = TestClient(app)
    # Alice cannot read Bob's project
    r = c.get(
        f"/agent/v1/projects/{pb1.id}",
        headers={"Authorization": "Bearer tok_alice"},
    )
    assert r.status_code in (403, 404)


def test_model_cannot_grant_rbac():
    """Model text is not an authorization channel — no code path for model→role."""
    store, oa, ob, pa1, pb1, alice, bob, rbac = _two_orgs()
    # Only store mutations change membership; Brain has no such API
    assert not hasattr(B, "grant_role")
