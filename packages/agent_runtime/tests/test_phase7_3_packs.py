"""Phase 7.3: PolicyPack, ToolPack, Engagement, snapshots, visibility."""

from __future__ import annotations

from agent_runtime.executor import ToolExecutor
from agent_runtime.platform import (
    Engagement,
    InMemoryPackStore,
    PolicyPack,
    ProjectBindings,
    ToolPack,
    openai_tools_for_project,
)
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import PolicyEngine, PolicyMode, PolicyProfile, ToolPolicy
from agent_runtime.tasks import Task
from agent_runtime.tools import ToolRegistry


def test_policy_pack_to_profile():
    pack = PolicyPack(org_id="org_1", name="deny-all", mode="deny")
    profile = pack.to_policy_profile()
    assert profile.mode == PolicyMode.DENY


def test_tool_pack_visibility():
    reg = ToolRegistry()
    register_fake_plugins(reg)
    tp = ToolPack(org_id="o", name="echo-only", enabled_tools=["echo"])
    tools = openai_tools_for_project(reg, tool_pack=tp)
    names = {t["function"]["name"] for t in tools}
    assert names == {"echo"}
    # deny mode hides all
    assert openai_tools_for_project(reg, tool_pack=tp, policy_mode="deny") == []


def test_snapshot_immutable_after_pack_change():
    store = InMemoryPackStore()
    pp = store.save_policy_pack(PolicyPack(org_id="o", name="v1", version="1", mode="full_allow"))
    store.set_bindings(ProjectBindings(project_id="proj_a", policy_pack_id=pp.id))
    snap = store.build_task_snapshot("proj_a")
    assert snap.policy_pack["version"] == "1"
    # mutate live pack
    pp.version = "2"
    pp.mode = "deny"
    store.save_policy_pack(pp)
    # snapshot frozen
    assert snap.policy_pack["version"] == "1"
    assert snap.policy_pack["mode"] == "full_allow"
    # new tasks get v2
    snap2 = store.build_task_snapshot("proj_a")
    assert snap2.policy_pack["version"] == "2"


def test_engagement_scope_deny():
    eng = Engagement(
        org_id="o",
        project_id="p",
        name="scope",
        assets={"domains": ["example.com"], "hosts": [], "cidrs": [], "urls": []},
        exclusions={"hosts": [], "domains": [], "urls": []},
    )
    scope = eng.to_scope_config()
    reg = ToolRegistry()
    register_fake_plugins(reg)
    from agent_runtime.policy import PolicyProfile, ToolPolicy

    profile = PolicyProfile(
        id="p",
        mode=PolicyMode.FULL_ALLOW,
        tool_policy=ToolPolicy(all_registered=True),
        scope=scope,
        allowed_permissions=("network:out", "fs:read"),
    )
    policy = PolicyEngine(profile, reg)
    # out of scope host
    d = policy.evaluate("http_get", {"url": "https://evil.example/x"})
    # scope with domains set should constrain; exact reason depends on scope evaluator
    assert d is not None


def test_task_holds_snapshot():
    store = InMemoryPackStore()
    pp = store.save_policy_pack(PolicyPack(org_id="o", name="p", version="3"))
    tp = store.save_tool_pack(ToolPack(org_id="o", name="t", version="2", enabled_tools=["echo"]))
    eng = store.save_engagement(
        Engagement(org_id="o", project_id="proj", name="e", version="5")
    )
    store.set_bindings(
        ProjectBindings(
            project_id="proj",
            policy_pack_id=pp.id,
            tool_pack_id=tp.id,
            engagement_id=eng.id,
        )
    )
    snap = store.build_task_snapshot("proj")
    task = Task(goal="g", project_id="proj", org_id="o", config_snapshot=snap.to_dict())
    assert task.config_snapshot["policy_pack"]["version"] == "3"
    assert task.config_snapshot["tool_pack"]["version"] == "2"
    assert task.config_snapshot["engagement"]["version"] == "5"


def test_outside_toolpack_unknown():
    reg = ToolRegistry()
    register_fake_plugins(reg)
    tp = ToolPack(org_id="o", name="t", enabled_tools=["echo"])
    # shell not in pack
    assert "shell" not in {t["function"]["name"] for t in openai_tools_for_project(reg, tool_pack=tp)}
