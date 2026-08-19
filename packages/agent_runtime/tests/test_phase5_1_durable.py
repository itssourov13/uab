"""Phase 5.1: durable task store, leases, ledger, recovery."""

from __future__ import annotations

import asyncio
import multiprocessing as mp
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from agent_runtime.brain.base import AssistantTurn, BrainBackend
from agent_runtime.checkpoint import Checkpoint, FileCheckpointStore, InMemoryCheckpointStore
from agent_runtime.checkpoint.service import CheckpointService
from agent_runtime.executor import ToolExecutor
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import PolicyEngine, PolicyMode, PolicyProfile, ToolPolicy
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


class ScriptedBrain(BrainBackend):
    def __init__(self, turns=None):
        self.turns = list(turns or [AssistantTurn(content="done", finish_reason="stop")])

    async def complete(self, messages, **kw):
        if not self.turns:
            return AssistantTurn(content="done", finish_reason="stop")
        item = self.turns.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _exec_stack(store):
    reg = ToolRegistry()
    plugins = register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(
            id="p",
            mode=PolicyMode.FULL_ALLOW,
            tool_policy=ToolPolicy(all_registered=True),
            allowed_permissions=("fs:read",),
        ),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    for p in plugins:
        ex.bind_plugin(p)
    return reg, policy, ex


def test_sqlite_persist(tmp_path):
    db = tmp_path / "t.db"
    store = SqliteTaskStore(db)
    t = store.create(Task(goal="g", budgets=TaskBudgets(max_iterations=5)))
    t.iteration_count = 3
    store.update(t)
    store2 = SqliteTaskStore(db)
    got = store2.get(t.id)
    assert got is not None
    assert got.iteration_count == 3
    assert got.budgets.max_iterations == 5


def test_claim_and_duplicate(tmp_path):
    store = SqliteTaskStore(tmp_path / "t.db")
    t = store.create(Task(goal="g"))
    store.claim(t.id, "w1", lease_seconds=30)
    with pytest.raises(ValueError):
        store.claim(t.id, "w2", lease_seconds=30)
    store.claim(t.id, "w1", lease_seconds=30)  # same worker ok


def test_stale_lease_recovery(tmp_path):
    store = SqliteTaskStore(tmp_path / "t.db")
    t = store.create(Task(goal="g"))
    store.transition(t.id, TaskStatus.RUNNING)
    store.claim(t.id, "w1", lease_seconds=0.01)
    time.sleep(0.05)
    recovered = store.recover_stale_leases()
    assert recovered
    got = store.get(t.id)
    assert got.worker_id is None
    assert got.status == TaskStatus.RECOVERY_REQUIRED


def test_ledger_lifecycle(tmp_path):
    store = SqliteTaskStore(tmp_path / "t.db")
    t = store.create(Task(goal="g"))
    e = LedgerEntry(task_id=t.id, tool_call_id="c1", tool_name="echo", status=LedgerStatus.STARTED)
    store.ledger_append(e)
    e.status = LedgerStatus.COMPLETED
    store.ledger_update(e)
    assert store.ledger_get(t.id, "c1").status == LedgerStatus.COMPLETED


def test_unknown_after_crash(tmp_path):
    store = SqliteTaskStore(tmp_path / "t.db")
    t = store.create(Task(goal="g"))
    store.ledger_append(
        LedgerEntry(task_id=t.id, tool_call_id="c1", tool_name="echo", status=LedgerStatus.STARTED)
    )
    changed = store.mark_started_unknown_after_crash(t.id)
    assert changed and changed[0].status == LedgerStatus.UNKNOWN_AFTER_CRASH


def test_cancelled_not_runnable(tmp_path):
    store = SqliteTaskStore(tmp_path / "t.db")
    t = store.create(Task(goal="g"))
    store.request_cancel(t.id)
    w = DurableWorker(
        store=store,
        registry=ToolRegistry(),
        policy=PolicyEngine(
            PolicyProfile(id="p", mode=PolicyMode.DENY, tool_policy=ToolPolicy(all_registered=True)),
            ToolRegistry(),
        ),
        executor=ToolExecutor(ToolRegistry(), PolicyEngine(
            PolicyProfile(id="p", mode=PolicyMode.DENY, tool_policy=ToolPolicy(all_registered=True)),
            ToolRegistry(),
        )),
        brain=ScriptedBrain(),
    )
    assert all(x.id != t.id for x in w.discover_runnable())


def test_counters_survive_restart(tmp_path):
    db = tmp_path / "t.db"
    store = SqliteTaskStore(db)
    t = store.create(Task(goal="g"))
    store.transition(t.id, TaskStatus.RUNNING)
    t = store.get(t.id)
    t.iteration_count = 7
    t.tool_call_count = 4
    store.update(t)
    store2 = SqliteTaskStore(db)
    got = store2.get(t.id)
    assert got.iteration_count == 7 and got.tool_call_count == 4


def test_checkpoint_meta(tmp_path):
    db = tmp_path / "t.db"
    store = SqliteTaskStore(db)
    ck = FileCheckpointStore(tmp_path / "ck")
    t = store.create(Task(goal="g"))
    svc = CheckpointService(ck, store)
    store.transition(t.id, TaskStatus.RUNNING)
    t = store.get(t.id)
    cp = svc.create_from_task(t, loop_state="RUNNING", history=[{"role": "user", "content": "g"}])
    meta = store.get_checkpoint_meta(t.id)
    assert meta and meta["checkpoint_id"] == cp.checkpoint_id
    loaded = ck.load(t.id)
    assert loaded is not None


@pytest.mark.asyncio
async def test_worker_runs_and_preserves(tmp_path):
    store = SqliteTaskStore(tmp_path / "t.db")
    reg, policy, ex = _exec_stack(store)
    brain = ScriptedBrain([AssistantTurn(content="ok", finish_reason="stop")])
    w = DurableWorker(
        store=store,
        registry=reg,
        policy=policy,
        executor=ex,
        brain=brain,
        checkpoint_store=InMemoryCheckpointStore(),
        config=WorkerConfig(worker_id="w-test"),
    )
    t = store.create(Task(goal="hello", budgets=TaskBudgets(max_iterations=5)))
    result = await w.run_task(t.id)
    assert result.status in ("DONE", "done", TaskStatus.SUCCEEDED.value) or result.final_response == "ok"
    got = store.get(t.id)
    assert got.iteration_count >= 1


@pytest.mark.asyncio
async def test_uncertain_blocks_auto_run(tmp_path):
    store = SqliteTaskStore(tmp_path / "t.db")
    reg, policy, ex = _exec_stack(store)
    t = store.create(Task(goal="g"))
    store.transition(t.id, TaskStatus.RUNNING)
    store.ledger_append(
        LedgerEntry(task_id=t.id, tool_call_id="c1", tool_name="echo", status=LedgerStatus.STARTED)
    )
    store.mark_started_unknown_after_crash(t.id)
    t = store.get(t.id)
    t.status = TaskStatus.RUNNING
    store.update(t)
    w = DurableWorker(
        store=store,
        registry=reg,
        policy=policy,
        executor=ex,
        brain=ScriptedBrain(),
        config=WorkerConfig(worker_id="w2", auto_resume_recovery=False),
    )
    result = await w.run_task(t.id)
    assert result.status == TaskStatus.RECOVERY_REQUIRED.value
    # ledger not completed by auto replay
    assert store.ledger_get(t.id, "c1").status == LedgerStatus.UNKNOWN_AFTER_CRASH


def test_task_isolation_ledger(tmp_path):
    store = SqliteTaskStore(tmp_path / "t.db")
    a = store.create(Task(goal="a"))
    b = store.create(Task(goal="b"))
    store.ledger_append(LedgerEntry(task_id=a.id, tool_call_id="c", tool_name="echo", status=LedgerStatus.COMPLETED))
    assert store.ledger_list(b.id) == []


def test_hub_not_source_of_truth(tmp_path):
    from agent_runtime.api.runtime_hub import RuntimeHub

    store = SqliteTaskStore(tmp_path / "t.db")
    reg, policy, ex = _exec_stack(store)
    hub = RuntimeHub(
        registry=reg, policy=policy, executor=ex, brain=ScriptedBrain(), task_store=store
    )
    t = hub.create_task(goal="durable")
    hub.states.clear()  # simulate process restart RAM loss
    assert hub.get_task(t.id) is not None
    assert hub.get_task(t.id).goal == "durable"


def _crash_child(db_path: str, barrier_path: str):
    """Subprocess: create task, mark tool started, claim, signal, sleep until killed."""
    store = SqliteTaskStore(db_path)
    t = store.create(Task(goal="crash-me", id="task_crash_demo"))
    store.transition(t.id, TaskStatus.RUNNING)
    t = store.get(t.id)
    t.iteration_count = 5
    t.tool_call_count = 2
    store.update(t)
    store.ledger_append(
        LedgerEntry(
            task_id=t.id,
            tool_call_id="call_mid",
            tool_name="echo",
            status=LedgerStatus.STARTED,
        )
    )
    store.claim(t.id, "victim-worker", lease_seconds=3600)
    Path(barrier_path).write_text("ready", encoding="utf-8")
    time.sleep(60)


def test_process_kill_recovery(tmp_path):
    db = str(tmp_path / "crash.db")
    barrier = str(tmp_path / "barrier.txt")
    proc = mp.Process(target=_crash_child, args=(db, barrier))
    proc.start()
    for _ in range(50):
        if Path(barrier).exists():
            break
        time.sleep(0.05)
    assert Path(barrier).exists()
    proc.kill()
    proc.join(timeout=5)
    assert not proc.is_alive()

    store = SqliteTaskStore(db)
    # expire lease artificially
    t = store.get("task_crash_demo")
    assert t is not None
    assert t.iteration_count == 5
    t.lease_until = datetime.now(timezone.utc) - timedelta(seconds=1)
    store.update(t)
    recovered = store.recover_stale_leases()
    assert recovered
    t2 = store.get("task_crash_demo")
    assert t2.iteration_count == 5
    assert t2.tool_call_count == 2
    assert t2.status == TaskStatus.RECOVERY_REQUIRED
    led = store.ledger_get("task_crash_demo", "call_mid")
    assert led is not None
    assert led.status == LedgerStatus.UNKNOWN_AFTER_CRASH
