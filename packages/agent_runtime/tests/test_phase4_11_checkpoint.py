"""Phase 4.11: checkpoint, resume, pause, cancel."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_runtime.brain.base import AssistantTurn, BrainBackend
from agent_runtime.checkpoint import (
    CHECKPOINT_SCHEMA_VERSION,
    Checkpoint,
    CheckpointService,
    FileCheckpointStore,
    InMemoryCheckpointStore,
)
from agent_runtime.executor import ToolExecutor
from agent_runtime.loop import AutonomousLoop, LoopState
from agent_runtime.memory import MemoryProvider
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import PolicyEngine, PolicyMode, PolicyProfile, ToolPolicy
from agent_runtime.tasks import InMemoryTaskStore, Task, TaskBudgets, TaskStatus
from agent_runtime.tools import ToolRegistry


class ScriptedBrain(BrainBackend):
    def __init__(self, turns):
        self.turns = list(turns)

    async def complete(self, messages, **kw):
        if not self.turns:
            return AssistantTurn(content="done", finish_reason="stop")
        item = self.turns.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_checkpoint_roundtrip(tmp_path):
    store = FileCheckpointStore(tmp_path / "ck")
    cp = Checkpoint(task_id="t1", iteration_count=3, history=[{"role": "user", "content": "hi"}])
    store.save(cp)
    loaded = store.load("t1")
    assert loaded is not None
    assert loaded.iteration_count == 3
    assert loaded.schema_version == CHECKPOINT_SCHEMA_VERSION


def test_corrupt_rejected(tmp_path):
    store = FileCheckpointStore(tmp_path / "ck")
    d = store._task_dir("t1")
    (d / "latest.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):
        store.load("t1")


def test_bad_schema_version():
    with pytest.raises(ValueError):
        Checkpoint.from_dict({"task_id": "t", "schema_version": 999})


def test_task_isolation_checkpoints():
    store = InMemoryCheckpointStore()
    store.save(Checkpoint(task_id="A", iteration_count=1))
    store.save(Checkpoint(task_id="B", iteration_count=9))
    assert store.load("A").iteration_count == 1
    assert store.load("B").iteration_count == 9


def test_cancelled_not_discoverable():
    store = InMemoryCheckpointStore()
    ts = InMemoryTaskStore()
    svc = CheckpointService(store, ts)
    store.save(Checkpoint(task_id="x", task_status="cancelled", cancel_requested=True))
    assert svc.discover_recoverable() == []


def test_no_arbitrary_deserialize():
    # only dict JSON path
    with pytest.raises(ValueError):
        Checkpoint.from_dict("not a dict")  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_pause_and_cancel_checkpoint():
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
            AssistantTurn(content="final", finish_reason="stop"),
        ]
    )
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
    ts = InMemoryTaskStore()
    ck = InMemoryCheckpointStore()
    loop = AutonomousLoop(
        brain=brain,
        registry=reg,
        executor=ex,
        store=ts,
        memory=MemoryProvider(),
        checkpoint_store=ck,
    )
    task = Task(goal="g", budgets=TaskBudgets(max_iterations=5))
    ts.create(task)
    # cancel mid-flight before run
    task.cancel_requested = True
    ts.update(task)
    result = await loop.run(task)
    assert result.status == LoopState.CANCELLED.value


@pytest.mark.asyncio
async def test_resume_restores_counters():
    brain = ScriptedBrain([AssistantTurn(content="after resume", finish_reason="stop")])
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
    ts = InMemoryTaskStore()
    ck = InMemoryCheckpointStore()
    loop = AutonomousLoop(
        brain=brain, registry=reg, executor=ex, store=ts, checkpoint_store=ck
    )
    task = Task(goal="g", budgets=TaskBudgets(max_iterations=10))
    ts.create(task)
    ts.transition(task.id, TaskStatus.RUNNING)
    task = ts.get(task.id)
    task.iteration_count = 4
    task.tool_call_count = 7
    ts.update(task)
    # create checkpoint as if mid-run
    svc = CheckpointService(ck, ts)
    cp = svc.create_from_task(
        task,
        loop_state="CONTINUING",
        history=[
            {"role": "user", "content": "g"},
            {"role": "assistant", "content": "working"},
        ],
        wall_time_s=12.0,
    )
    # new loop instance simulates restart
    loop2 = AutonomousLoop(
        brain=brain, registry=reg, executor=ex, store=ts, checkpoint_store=ck
    )
    loop2._task = ts.get(task.id)
    loop2.resume_from_checkpoint(cp)
    assert loop2._task.iteration_count == 4
    assert loop2._task.tool_call_count == 7
    assert len(loop2.history.messages) == 2
    result = await loop2.run(loop2._task)
    assert result.status == LoopState.DONE.value
    # iterations continue from restored base
    assert loop2._task.iteration_count >= 4


@pytest.mark.asyncio
async def test_cancelled_cannot_resume():
    reg = ToolRegistry()
    register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.DENY, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ts = InMemoryTaskStore()
    ck = InMemoryCheckpointStore()
    loop = AutonomousLoop(
        brain=ScriptedBrain([]),
        registry=reg,
        executor=ToolExecutor(reg, policy),
        store=ts,
        checkpoint_store=ck,
    )
    task = Task(goal="g")
    ts.create(task)
    task.cancel_requested = True
    ts.update(task)
    loop._task = task
    ck.save(Checkpoint(task_id=task.id, cancel_requested=True, task_status="cancelled"))
    with pytest.raises(RuntimeError):
        loop.resume_from_checkpoint()


def test_atomic_latest(tmp_path):
    store = FileCheckpointStore(tmp_path / "ck")
    store.save(Checkpoint(task_id="t", iteration_count=1))
    store.save(Checkpoint(task_id="t", iteration_count=2))
    assert store.load("t").iteration_count == 2
