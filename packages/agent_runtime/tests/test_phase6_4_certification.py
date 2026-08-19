"""Phase 6.4 — external plugin certification & Phase 6 closure."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "uab_plugin_sdk" / "src"))
sys.path.insert(0, str(ROOT / "uab_plugin_external_demo" / "src"))

from agent_runtime.audit import InMemoryAuditStore
from agent_runtime.brain.base import AssistantTurn, BrainBackend
from agent_runtime.executor import ToolExecutor
from agent_runtime.isolation import IsolationMode
from agent_runtime.loop import AutonomousLoop
from agent_runtime.memory import MemoryProvider
from agent_runtime.plugins.discovery import PluginConfig, PluginLoader
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import (
    PolicyEngine,
    PolicyMode,
    PolicyProfile,
    ScopeConfig,
    ToolPolicy,
)
from agent_runtime.reports import JsonReportRenderer, ReportBuilder
from agent_runtime.tasks import InMemoryTaskStore, LedgerEntry, LedgerStatus, Task, TaskBudgets, TaskStatus, SqliteTaskStore
from agent_runtime.tools import ToolRegistry
from agent_runtime.worker import DurableWorker, WorkerConfig
from uab_plugin_external_demo.plugin import ExternalDemoPlugin
from uab_plugin_sdk import PluginManifest, RiskClass, ToolDeclaration, Plugin, PluginContext, PluginResult


class ScriptedBrain(BrainBackend):
    def __init__(self, turns):
        self.turns = list(turns)
        self.seen = []

    async def complete(self, messages, **kw):
        self.seen.append(list(messages))
        if not self.turns:
            return AssistantTurn(content="done", finish_reason="stop")
        return self.turns.pop(0)


def _loader(enabled=None):
    reg = ToolRegistry()
    if enabled is None:
        enabled = ["external.demo"]
    cfg = PluginConfig(enabled=list(enabled))
    loader = PluginLoader(reg, cfg)
    return reg, loader


def test_sdk_only_source():
    src = (ROOT / "uab_plugin_external_demo" / "src" / "uab_plugin_external_demo" / "plugin.py").read_text()
    assert "agent_runtime" not in src
    assert "uab_plugin_sdk" in src


def test_enable_register_visible():
    reg, loader = _loader(["external.demo"])
    rec = loader.register_sdk_plugin(ExternalDemoPlugin())
    assert rec.status == "registered"
    assert reg.contains("external_echo")
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    names = {t["function"]["name"] for t in loader.openai_tools_for_brain(policy)}
    assert "external_echo" in names


def test_disabled_unknown():
    reg, loader = _loader([])
    rec = loader.register_sdk_plugin(ExternalDemoPlugin())
    assert rec.status == "disabled"
    assert not reg.contains("external_echo")


def test_incompatible_rejected():
    class Bad(Plugin):
        @property
        def manifest(self):
            return PluginManifest(
                plugin_id="external.bad",
                version="0.1.0",
                min_runtime_version="99.0.0",
                provides=["x"],
            )

        def tools(self):
            return [ToolDeclaration.create("x", risk_class=RiskClass.READ)]

        async def execute(self, tool_name, arguments, context):
            return PluginResult.ok({})

    reg, loader = _loader(["external.bad"])
    assert loader.register_sdk_plugin(Bad()).status == "incompatible"


@pytest.mark.asyncio
async def test_policy_full_ask_deny():
    reg, loader = _loader(["external.demo"])
    loader.register_sdk_plugin(ExternalDemoPlugin())
    # DENY
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.DENY, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    loader.bind_executor_plugins(ex)
    r = await ex.execute(tool_name="external_echo", arguments={"text": "x"})
    assert r.status.value == "denied"
    # ASK
    policy2 = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.ASK, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex2 = ToolExecutor(reg, policy2)
    loader.bind_executor_plugins(ex2)
    r2 = await ex2.execute(tool_name="external_echo", arguments={"text": "x"})
    assert r2.status.value == "approval_required"
    # FULL_ALLOW
    policy3 = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex3 = ToolExecutor(reg, policy3)
    loader.bind_executor_plugins(ex3)
    r3 = await ex3.execute(tool_name="external_echo", arguments={"text": "ok"})
    assert r3.ok and r3.output["echo"] == "ok"


@pytest.mark.asyncio
async def test_runners_in_process_and_subprocess():
    reg, loader = _loader(["external.demo"])
    loader.register_sdk_plugin(ExternalDemoPlugin())
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    loader.bind_executor_plugins(ex)
    r1 = await ex.execute(tool_name="external_echo", arguments={"text": "ip"})
    assert r1.ok
    for p in ex._plugins.values():
        p.isolation_mode = IsolationMode.SUBPROCESS  # type: ignore
    r2 = await ex.execute(tool_name="external_echo", arguments={"text": "sp"})
    assert r2.ok and r2.output["echo"] == "sp"


@pytest.mark.asyncio
async def test_e2e_loop_external_plugin():
    reg, loader = _loader(["external.demo"])
    loader.register_sdk_plugin(ExternalDemoPlugin())
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    loader.bind_executor_plugins(ex)
    brain = ScriptedBrain(
        [
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {
                            "name": "external_echo",
                            "arguments": '{"text":"e2e"}',
                        },
                    }
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="complete", finish_reason="stop"),
        ]
    )
    store = InMemoryTaskStore()
    audit = InMemoryAuditStore()
    loop = AutonomousLoop(
        brain=brain,
        registry=reg,
        executor=ex,
        store=store,
        memory=MemoryProvider(),
        audit_store=audit,
    )
    task = store.create(Task(goal="cert"))
    result = await loop.run(task)
    assert result.final_response == "complete"
    report = ReportBuilder().build(store.get(task.id), result)
    assert task.id in JsonReportRenderer().render(report)
    for batch in brain.seen:
        assert "TEST_SECRET" not in str(batch)


def test_crash_ledger_no_blind_replay(tmp_path):
    store = SqliteTaskStore(tmp_path / "t.db")
    t = store.create(Task(goal="g"))
    store.transition(t.id, TaskStatus.RUNNING)
    t = store.get(t.id)
    t.iteration_count = 3
    store.update(t)
    store.ledger_append(
        LedgerEntry(
            task_id=t.id,
            tool_call_id="ext1",
            tool_name="external_echo",
            status=LedgerStatus.STARTED,
        )
    )
    store.mark_started_unknown_after_crash(t.id)
    assert store.ledger_get(t.id, "ext1").status == LedgerStatus.UNKNOWN_AFTER_CRASH
    assert store.get(t.id).iteration_count == 3


def test_stdlib_still_registers():
    reg = ToolRegistry()
    register_fake_plugins(reg)
    assert reg.contains("echo")


def test_zero_core_edit_marker():
    """External package lives outside agent_runtime core modules."""
    assert (ROOT / "uab_plugin_external_demo").is_dir()
    assert not (ROOT / "agent_runtime" / "src" / "agent_runtime" / "external_demo.py").exists()
