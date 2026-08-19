"""Phase 4.10: memory provider and context builder."""

from __future__ import annotations

import pytest

from agent_runtime.brain.base import AssistantTurn, BrainBackend
from agent_runtime.executor import ToolExecutor
from agent_runtime.loop import AutonomousLoop, LoopState
from agent_runtime.memory import (
    ContextBudget,
    ContextBuilder,
    MemoryDurability,
    MemoryLayer,
    MemoryProvider,
    MemoryRecord,
    ToolObservation,
)
from agent_runtime.memory.estimate import estimate_tokens
from agent_runtime.memory.redact import redact_text
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import PolicyEngine, PolicyMode, PolicyProfile, ToolPolicy
from agent_runtime.tasks import InMemoryTaskStore, Task, TaskBudgets


def test_memory_write_read_delete():
    m = MemoryProvider()
    r = MemoryRecord(task_id="t1", type="note", content="hello")
    m.add(r)
    assert m.get("t1", r.id).content == "hello"
    r.content = "updated"
    m.update(r)
    assert m.get("t1", r.id).content == "updated"
    assert m.delete("t1", r.id)
    assert m.get("t1", r.id) is None


def test_task_isolation():
    m = MemoryProvider()
    m.add(MemoryRecord(task_id="A", type="x", content="secretA"))
    m.add(MemoryRecord(task_id="B", type="x", content="secretB"))
    assert all(r.content != "secretB" for r in m.list("A"))
    assert all(r.content != "secretA" for r in m.list("B"))


def test_search_isolation():
    m = MemoryProvider()
    m.add(MemoryRecord(task_id="A", type="finding", content="port 22 open"))
    m.add(MemoryRecord(task_id="B", type="finding", content="port 22 open"))
    assert len(m.search("A", "port")) == 1


def test_redaction():
    assert "SECRET" not in redact_text("api_key=SECRET123")
    m = MemoryProvider(redact=True)
    r = m.add(MemoryRecord(task_id="t", type="x", content="password=hunter2"))
    assert "hunter2" not in str(r.content)


def test_durable_vs_task_local():
    m = MemoryProvider()
    m.add(
        MemoryRecord(
            task_id="t",
            type="finding",
            content={"host": "10.0.0.1"},
            durability=MemoryDurability.DURABLE,
        )
    )
    m.add(
        MemoryRecord(
            task_id="t",
            type="scratch",
            content="tmp",
            durability=MemoryDurability.TASK_LOCAL,
        )
    )
    assert len(m.list("t", durability=MemoryDurability.DURABLE)) == 1


def test_context_priority_and_limits():
    task = Task(goal="scan", scope={"hosts": ["10.0.0.1"]})
    hist = [{"role": "user", "content": f"msg{i}"} for i in range(100)]
    b = ContextBuilder(ContextBudget(max_messages=5, max_context_chars=50_000))
    built = b.build(task, history_messages=hist)
    assert built.compacted
    assert len([m for m in built.messages if m["role"] == "user"]) <= 5
    # scope preserved
    assert any("10.0.0.1" in str(m.get("content")) for m in built.messages)


def test_observation_truncation():
    b = ContextBuilder(ContextBudget(max_observation_chars=50))
    obs = ToolObservation(
        tool_call_id="c1",
        tool_name="echo",
        status="success",
        content="x" * 500,
    )
    out = b.bound_observation(obs)
    assert out.truncated
    assert len(out.content) < 500
    assert "truncated" in out.content


def test_token_estimate():
    assert estimate_tokens("abcd") >= 1


def test_compaction_stable():
    task = Task(goal="g")
    hist = [{"role": "assistant", "content": "y" * 100} for _ in range(30)]
    b = ContextBuilder(ContextBudget(max_messages=3, max_context_chars=5000))
    c1 = b.build(task, history_messages=hist)
    c2 = b.build(task, history_messages=hist)
    assert c1.compacted and c2.compacted
    assert len(c1.messages) == len(c2.messages)


def test_memory_does_not_authorize():
    # Memory has no policy methods — structural check
    assert not hasattr(MemoryProvider, "evaluate")


class ScriptedBrain(BrainBackend):
    def __init__(self, turns):
        self.turns = list(turns)

    async def complete(self, messages, **kw):
        self.last = messages
        if not self.turns:
            return AssistantTurn(content="done", finish_reason="stop")
        return self.turns.pop(0)


@pytest.mark.asyncio
async def test_loop_with_memory_compat():
    brain = ScriptedBrain(
        [
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "echo", "arguments": '{"text":"hi"}'},
                    }
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="finished", finish_reason="stop"),
        ]
    )
    from agent_runtime.tools import ToolRegistry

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
    store = InMemoryTaskStore()
    mem = MemoryProvider()
    loop = AutonomousLoop(
        brain=brain,
        registry=reg,
        executor=ex,
        store=store,
        memory=mem,
        context_builder=ContextBuilder(ContextBudget(max_messages=20)),
    )
    task = Task(goal="demo", budgets=TaskBudgets(max_iterations=5))
    store.create(task)
    result = await loop.run(task)
    assert result.status == LoopState.DONE.value
    assert mem.list(task.id, type="tool_observation")
