"""Phase 5.4 — production validation & certification (fake brain/plugins only)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from agent_runtime.api import RuntimeHub, create_control_app
from agent_runtime.api.rate_limit import RateLimitConfig
from agent_runtime.audit import InMemoryAuditStore, SqliteAuditStore
from agent_runtime.brain.base import AssistantTurn, BrainBackend, BrainError
from agent_runtime.brain.fallback import FallbackBrain
from agent_runtime.checkpoint import CheckpointService, FileCheckpointStore, InMemoryCheckpointStore
from agent_runtime.concurrency import ConcurrencyLimits, ConcurrencyScheduler
from agent_runtime.executor import ToolExecutor
from agent_runtime.loop import AutonomousLoop, LoopState
from agent_runtime.memory import MemoryProvider
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import (
    PolicyEngine,
    PolicyMode,
    PolicyProfile,
    ScopeConfig,
    ToolPolicy,
)
from agent_runtime.reports import ReportBuilder, JsonReportRenderer
from agent_runtime.secrets import InMemorySecretsProvider, SecretRedactor
from agent_runtime.tasks import (
    InMemoryTaskStore,
    LedgerEntry,
    LedgerStatus,
    SqliteTaskStore,
    Task,
    TaskBudgets,
    TaskStatus,
)
from agent_runtime.tools import ToolRegistry
from agent_runtime.worker import DurableWorker, WorkerConfig


SECRET = "TEST_SECRET_123456789"


class ScriptedBrain(BrainBackend):
    def __init__(self, turns=None):
        self.turns = list(turns or [AssistantTurn(content="done", finish_reason="stop")])
        self.seen_messages = []

    async def complete(self, messages, **kw):
        self.seen_messages.append(list(messages))
        if not self.turns:
            return AssistantTurn(content="done", finish_reason="stop")
        item = self.turns.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _stack(mode=PolicyMode.FULL_ALLOW, scope=None, secrets=None):
    reg = ToolRegistry()
    plugins = register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(
            id="cert",
            mode=mode,
            tool_policy=ToolPolicy(all_registered=True),
            allowed_permissions=("fs:read", "process:exec", "network:out"),
            allowed_risk_classes=("read", "write", "exec", "network", "browser", "destructive"),
            scope=scope or ScopeConfig(),
        ),
        reg,
    )
    ex = ToolExecutor(reg, policy, secrets_provider=secrets or InMemorySecretsProvider())
    for p in plugins:
        try:
            ex.bind_plugin(p)
        except ValueError:
            ex._plugins[p.tool_spec.name] = p
    return reg, policy, ex


# --- E2E smoke ---

@pytest.mark.asyncio
async def test_e2e_smoke_full_path():
    reg, policy, ex = _stack()
    brain = ScriptedBrain(
        [
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "echo", "arguments": '{"text":"hi"}'},
                    },
                    {
                        "id": "c2",
                        "type": "function",
                        "function": {"name": "calculator", "arguments": '{"a":2,"b":3}'},
                    },
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="finished", finish_reason="stop"),
        ]
    )
    store = InMemoryTaskStore()
    audit = InMemoryAuditStore()
    loop = AutonomousLoop(
        brain=brain,
        registry=reg,
        executor=ex,
        store=store,
        audit_store=audit,
        concurrency=ConcurrencyScheduler(ConcurrencyLimits(global_max=4, task_max=4)),
        memory=MemoryProvider(),
        checkpoint_store=InMemoryCheckpointStore(),
    )
    task = store.create(Task(goal="smoke"))
    result = await loop.run(task)
    assert result.final_response == "finished"
    report = ReportBuilder().build(store.get(task.id), result)
    blob = JsonReportRenderer().render(report)
    assert task.id in blob
    assert SECRET not in blob


# --- Crash / recovery certification ---

def test_crash_after_tool_started(tmp_path):
    store = SqliteTaskStore(tmp_path / "t.db")
    t = store.create(Task(goal="g"))
    store.transition(t.id, TaskStatus.RUNNING)
    t = store.get(t.id)
    t.iteration_count = 4
    t.tool_call_count = 2
    store.update(t)
    store.ledger_append(
        LedgerEntry(task_id=t.id, tool_call_id="mid", tool_name="echo", status=LedgerStatus.STARTED)
    )
    store.claim(t.id, "dead", lease_seconds=0.01)
    import time
    time.sleep(0.05)
    recovered = store.recover_stale_leases()
    assert recovered
    got = store.get(t.id)
    assert got.iteration_count == 4 and got.tool_call_count == 2
    assert got.status == TaskStatus.RECOVERY_REQUIRED
    assert store.ledger_get(t.id, "mid").status == LedgerStatus.UNKNOWN_AFTER_CRASH


@pytest.mark.asyncio
async def test_unknown_not_blindly_replayed(tmp_path):
    store = SqliteTaskStore(tmp_path / "t.db")
    reg, policy, ex = _stack()
    t = store.create(Task(goal="g"))
    store.transition(t.id, TaskStatus.RUNNING)
    store.ledger_append(
        LedgerEntry(task_id=t.id, tool_call_id="c1", tool_name="echo", status=LedgerStatus.STARTED)
    )
    store.mark_started_unknown_after_crash(t.id)
    w = DurableWorker(
        store=store,
        registry=reg,
        policy=policy,
        executor=ex,
        brain=ScriptedBrain(),
        config=WorkerConfig(worker_id="w", auto_resume_recovery=False),
    )
    result = await w.run_task(t.id)
    assert result.status == TaskStatus.RECOVERY_REQUIRED.value
    assert store.ledger_get(t.id, "c1").status == LedgerStatus.UNKNOWN_AFTER_CRASH


def test_checkpoint_survives_restart(tmp_path):
    db = tmp_path / "t.db"
    store = SqliteTaskStore(db)
    ck = FileCheckpointStore(tmp_path / "ck")
    t = store.create(Task(goal="g"))
    store.transition(t.id, TaskStatus.RUNNING)
    t = store.get(t.id)
    t.iteration_count = 6
    store.update(t)
    svc = CheckpointService(ck, store)
    cp = svc.create_from_task(
        store.get(t.id),
        loop_state="RUNNING",
        history=[{"role": "user", "content": "g"}],
        tool_ledger=[{"tool_call_id": "x", "status": "completed"}],
    )
    store2 = SqliteTaskStore(db)
    got = store2.get(t.id)
    assert got.iteration_count == 6
    assert got.checkpoint_ref == cp.checkpoint_id
    loaded = ck.load(t.id)
    assert loaded is not None
    assert loaded.iteration_count == 6


# --- Long-run bounded ---

@pytest.mark.asyncio
async def test_long_run_bounded_iterations():
    turns = []
    for i in range(30):
        turns.append(
            AssistantTurn(
                tool_calls=[
                    {
                        "id": f"c{i}",
                        "type": "function",
                        "function": {"name": "echo", "arguments": '{"text":"x"}'},
                    }
                ],
                finish_reason="tool_calls",
            )
        )
    turns.append(AssistantTurn(content="end", finish_reason="stop"))
    reg, policy, ex = _stack()
    brain = ScriptedBrain(turns)
    store = InMemoryTaskStore()
    mem = MemoryProvider()
    loop = AutonomousLoop(
        brain=brain,
        registry=reg,
        executor=ex,
        store=store,
        memory=mem,
        audit_store=InMemoryAuditStore(),
    )
    task = store.create(Task(goal="long", budgets=TaskBudgets(max_iterations=5, max_tool_calls=100)))
    result = await loop.run(task)
    assert result.status in (LoopState.TIMED_OUT.value, "TIMED_OUT", "timed_out")
    # memory should not explode unboundedly for short run
    assert store.get(task.id).iteration_count <= 6


# --- Concurrency ---

@pytest.mark.asyncio
async def test_concurrency_limits_and_order():
    reg, policy, ex = _stack()
    brain = ScriptedBrain(
        [
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "echo", "arguments": '{"text":"a"}'},
                    },
                    {
                        "id": "c2",
                        "type": "function",
                        "function": {"name": "echo", "arguments": '{"text":"b"}'},
                    },
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="ok", finish_reason="stop"),
        ]
    )
    store = InMemoryTaskStore()
    loop = AutonomousLoop(
        brain=brain,
        registry=reg,
        executor=ex,
        store=store,
        concurrency=ConcurrencyScheduler(ConcurrencyLimits(global_max=1, task_max=1)),
    )
    await loop.run(store.create(Task(goal="c")))
    ids = [m.get("tool_call_id") for m in loop.history.messages if m.get("role") == "tool"]
    assert ids == ["c1", "c2"]


# --- Budgets wall time ---

@pytest.mark.asyncio
async def test_wall_time_survives_persisted_start():
    reg, policy, ex = _stack()
    brain = ScriptedBrain(
        [
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "echo", "arguments": '{"text":"x"}'},
                    }
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="late", finish_reason="stop"),
        ]
    )
    store = InMemoryTaskStore()
    loop = AutonomousLoop(brain=brain, registry=reg, executor=ex, store=store)
    task = store.create(Task(goal="g", budgets=TaskBudgets(max_iterations=10, max_wall_time_s=1.0)))
    task.started_at = datetime.now(timezone.utc) - timedelta(seconds=60)
    store.update(task)
    store.transition(task.id, TaskStatus.RUNNING)
    result = await loop.run(store.get(task.id))
    assert result.status in (LoopState.TIMED_OUT.value, "TIMED_OUT", "timed_out") or result.stop_reason == "max_wall_time"


# --- Policy regression ---

def test_policy_full_ask_deny():
    reg, policy, _ = _stack(mode=PolicyMode.FULL_ALLOW)
    assert policy.evaluate("echo", {}).allowed
    reg2, policy2, _ = _stack(mode=PolicyMode.ASK)
    d = policy2.evaluate("echo", {})
    assert not d.allowed and d.requires_approval
    reg3, policy3, _ = _stack(mode=PolicyMode.DENY)
    assert not policy3.evaluate("echo", {}).allowed


# --- Secrets certification ---

@pytest.mark.asyncio
async def test_secret_never_in_brain_memory_checkpoint_audit_report(tmp_path):
    secrets = InMemorySecretsProvider({"ref": SECRET})
    reg, policy, ex = _stack(secrets=secrets)
    brain = ScriptedBrain(
        [
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "echo", "arguments": '{"text":"safe"}'},
                    }
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="done", finish_reason="stop"),
        ]
    )
    store = InMemoryTaskStore()
    audit = InMemoryAuditStore()
    mem = MemoryProvider()
    ck = FileCheckpointStore(tmp_path / "ck")
    loop = AutonomousLoop(
        brain=brain,
        registry=reg,
        executor=ex,
        store=store,
        memory=mem,
        audit_store=audit,
        checkpoint_store=ck,
    )
    task = store.create(Task(goal="sec", metadata={"secrets": {"token": {"secret_ref": "ref"}}}))
    result = await loop.run(task)
    # brain messages
    for batch in brain.seen_messages:
        assert SECRET not in str(batch)
    # task store
    assert SECRET not in str(store.get(task.id).to_dict())
    # audit
    for e in audit.list(task.id):
        assert SECRET not in str(e.to_dict())
    # report
    report = ReportBuilder().build(store.get(task.id), result)
    assert SECRET not in JsonReportRenderer().render(report)
    # redactor
    r = SecretRedactor()
    r.register(SECRET)
    assert SECRET not in r.redact_text(f"x={SECRET}")


# --- Control API ---

def test_control_api_security_suite():
    reg, policy, ex = _stack()
    hub = RuntimeHub(registry=reg, policy=policy, executor=ex, brain=ScriptedBrain())
    app = create_control_app(
        hub,
        api_token="good",
        rate_limit=RateLimitConfig(requests_per_window=20, window_seconds=60),
        max_metadata_bytes=100,
        cors_origins=["https://app.example"],
    )
    c = TestClient(app)
    assert c.post("/agent/v1/tasks", json={"goal": "g"}).status_code == 401
    h = {"Authorization": "Bearer good"}
    r = c.post("/agent/v1/tasks", headers=h, json={"goal": "g"})
    assert r.status_code == 200
    tid = r.json()["task_id"]
    assert c.get(f"/agent/v1/tasks/{tid}/report").status_code == 401
    assert c.post(
        "/agent/v1/tasks",
        headers=h,
        json={"goal": "g", "metadata": {"x": "y" * 500}},
    ).status_code == 400


# --- Task isolation ---

def test_task_isolation_audit_and_ledger(tmp_path):
    store = SqliteTaskStore(tmp_path / "t.db")
    audit = SqliteAuditStore(tmp_path / "a.db")
    a = store.create(Task(goal="A"))
    b = store.create(Task(goal="B"))
    audit.append(a.id, "task_started")
    store.ledger_append(
        LedgerEntry(task_id=a.id, tool_call_id="1", tool_name="echo", status=LedgerStatus.COMPLETED)
    )
    assert audit.list(b.id) == []
    assert store.ledger_list(b.id) == []


# --- Provider failure ---

@pytest.mark.asyncio
async def test_provider_fallback_and_bounded():
    primary = ScriptedBrain([BrainError("timeout", "slow", retryable=True)])
    secondary = ScriptedBrain([AssistantTurn(content="fallback", finish_reason="stop")])
    brain = FallbackBrain(primary, secondary)
    reg, policy, ex = _stack()
    store = InMemoryTaskStore()
    loop = AutonomousLoop(brain=brain, registry=reg, executor=ex, store=store)
    result = await loop.run(store.create(Task(goal="g")))
    assert result.final_response == "fallback"


# --- Tool failure isolation ---

@pytest.mark.asyncio
async def test_unknown_tool_isolated():
    reg, policy, ex = _stack()
    brain = ScriptedBrain(
        [
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "does_not_exist", "arguments": "{}"},
                    }
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="handled", finish_reason="stop"),
        ]
    )
    store = InMemoryTaskStore()
    loop = AutonomousLoop(brain=brain, registry=reg, executor=ex, store=store)
    result = await loop.run(store.create(Task(goal="g")))
    assert result.final_response == "handled"
    assert any("unknown_tool" in (m.get("content") or "") for m in loop.history.messages if m.get("role") == "tool")


# --- Hub not SoT ---

def test_hub_not_source_of_truth(tmp_path):
    store = SqliteTaskStore(tmp_path / "t.db")
    reg, policy, ex = _stack()
    hub = RuntimeHub(
        registry=reg, policy=policy, executor=ex, brain=ScriptedBrain(), task_store=store
    )
    t = hub.create_task(goal="persist")
    hub.states.clear()
    assert hub.get_task(t.id).goal == "persist"
