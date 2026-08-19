"""Phase 5.2: audit, SSE, concurrency, wall-time budgets."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from agent_runtime.api import RuntimeHub, create_control_app
from agent_runtime.audit import InMemoryAuditStore, SqliteAuditStore
from agent_runtime.brain.base import AssistantTurn, BrainBackend
from agent_runtime.concurrency import ConcurrencyLimits, ConcurrencyScheduler
from agent_runtime.executor import ToolExecutor
from agent_runtime.loop import AutonomousLoop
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
        return self.turns.pop(0)


def _stack(mode=PolicyMode.FULL_ALLOW):
    reg = ToolRegistry()
    plugins = register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(
            id="p",
            mode=mode,
            tool_policy=ToolPolicy(all_registered=True),
            allowed_permissions=("fs:read",),
        ),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    for p in plugins:
        ex.bind_plugin(p)
    return reg, policy, ex


def test_audit_sequence_and_isolation(tmp_path):
    store = SqliteAuditStore(tmp_path / "a.db")
    e1 = store.append("t1", "task_started")
    e2 = store.append("t1", "tool_started", tool="echo")
    assert e1.sequence == 1 and e2.sequence == 2
    store.append("t2", "task_started")
    assert [e.sequence for e in store.list("t1")] == [1, 2]
    assert len(store.list("t2")) == 1


def test_audit_survives_restart(tmp_path):
    path = tmp_path / "a.db"
    s1 = SqliteAuditStore(path)
    s1.append("t", "task_started")
    s2 = SqliteAuditStore(path)
    assert s2.list("t")[0].type == "task_started"


def test_audit_redaction():
    s = InMemoryAuditStore()
    e = s.append("t", "x", msg="password=secret123")
    assert "secret123" not in str(e.metadata)


@pytest.mark.asyncio
async def test_concurrent_two_tools():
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
                        "function": {
                            "name": "calculator",
                            "arguments": '{"a":1,"b":2}',
                        },
                    },
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="done", finish_reason="stop"),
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
    )
    task = store.create(Task(goal="g"))
    result = await loop.run(task)
    assert result.final_response == "done"
    tool_msgs = [m for m in loop.history.messages if m.get("role") == "tool"]
    assert len(tool_msgs) == 2
    ids = {m.get("tool_call_id") for m in tool_msgs}
    assert "c1" in ids and "c2" in ids


@pytest.mark.asyncio
async def test_deny_never_executes():
    reg, policy, ex = _stack(mode=PolicyMode.DENY)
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
            AssistantTurn(content="ok", finish_reason="stop"),
        ]
    )
    store = InMemoryTaskStore()
    loop = AutonomousLoop(brain=brain, registry=reg, executor=ex, store=store)
    await loop.run(store.create(Task(goal="g")))
    content = [m for m in loop.history.messages if m.get("role") == "tool"][0]["content"]
    assert "denied" in content


@pytest.mark.asyncio
async def test_wall_time_uses_persisted_start():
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
    task = store.create(
        Task(goal="g", budgets=TaskBudgets(max_iterations=10, max_wall_time_s=1.0))
    )
    # pretend task started long ago
    task.started_at = datetime.now(timezone.utc) - timedelta(seconds=30)
    store.update(task)
    store.transition(task.id, TaskStatus.RUNNING)
    result = await loop.run(store.get(task.id))
    assert result.status in ("TIMED_OUT", "timed_out") or result.stop_reason == "max_wall_time"


def test_sse_historical_and_auth():
    reg, policy, ex = _stack()
    audit = InMemoryAuditStore()
    hub = RuntimeHub(
        registry=reg,
        policy=policy,
        executor=ex,
        brain=ScriptedBrain([AssistantTurn(content="x", finish_reason="stop")]),
        audit_store=audit,
    )
    app = create_control_app(hub, api_token="tok")
    c = TestClient(app)
    tid = c.post(
        "/agent/v1/tasks",
        headers={"Authorization": "Bearer tok"},
        json={"goal": "g"},
    ).json()["task_id"]
    audit.append(tid, "task_started")
    audit.append(tid, "task_completed")
    # unauthorized
    assert c.get(f"/agent/v1/tasks/{tid}/events").status_code == 401
    with c.stream(
        "GET",
        f"/agent/v1/tasks/{tid}/events",
        headers={"Authorization": "Bearer tok"},
    ) as r:
        assert r.status_code == 200
        body = b"".join(r.iter_bytes())
    assert b"task_started" in body


@pytest.mark.asyncio
async def test_concurrency_scheduler_bounds():
    sched = ConcurrencyScheduler(ConcurrencyLimits(global_max=1, task_max=1))
    order = []

    async def job(n):
        async def run():
            order.append(f"start{n}")
            await asyncio.sleep(0.05)
            order.append(f"end{n}")
            return n

        return await sched.run(task_id="t", tool_name="echo", tool_max_concurrency=1, coro=run())

    await asyncio.gather(job(1), job(2))
    # with global 1, starts are sequential
    assert order.index("end1") < order.index("start2") or order.index("end2") < order.index("start1")
