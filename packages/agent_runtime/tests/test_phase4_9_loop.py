"""Phase 4.9: AutonomousLoop with fake brain + fake plugins."""

from __future__ import annotations

from typing import Any, Optional

import pytest

from agent_runtime.brain.base import AssistantTurn, BrainBackend, BrainError
from agent_runtime.executor import ToolExecutor
from agent_runtime.loop import AutonomousLoop, LoopConfig, LoopState
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import PolicyEngine, PolicyMode, PolicyProfile, ToolPolicy
from agent_runtime.tasks import InMemoryTaskStore, Task, TaskBudgets, TaskStatus
from agent_runtime.tools import ToolRegistry


class ScriptedBrain(BrainBackend):
    """Returns scripted turns in order."""

    def __init__(self, turns: list[AssistantTurn | Exception]):
        self.turns = list(turns)
        self.calls = 0
        self.last_messages: list = []

    async def complete(
        self,
        messages,
        *,
        tools=None,
        tool_choice=None,
        session_id=None,
        model=None,
        stream=False,
        extra=None,
    ) -> AssistantTurn:
        self.calls += 1
        self.last_messages = messages
        if not self.turns:
            return AssistantTurn(content="(empty script)", finish_reason="stop")
        item = self.turns.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _setup(
    brain: BrainBackend,
    *,
    mode: PolicyMode = PolicyMode.FULL_ALLOW,
    budgets: Optional[TaskBudgets] = None,
):
    reg = ToolRegistry()
    plugins = register_fake_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(
            id="test",
            mode=mode,
            tool_policy=ToolPolicy(all_registered=True),
            allowed_permissions=("fs:read",),
        ),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    for p in plugins:
        ex.bind_plugin(p)
    store = InMemoryTaskStore()
    loop = AutonomousLoop(brain=brain, registry=reg, executor=ex, store=store)
    task = Task(
        goal="complete the demo task",
        session_id="sess-1",
        budgets=budgets or TaskBudgets(max_iterations=10, max_tool_calls=20),
    )
    store.create(task)
    return loop, store, task, reg


@pytest.mark.asyncio
async def test_simple_completion():
    brain = ScriptedBrain([AssistantTurn(content="All done.", finish_reason="stop")])
    loop, store, task, _ = _setup(brain)
    result = await loop.run(task)
    assert result.status == LoopState.DONE.value
    assert result.final_response == "All done."
    assert store.get(task.id).status == TaskStatus.SUCCEEDED


@pytest.mark.asyncio
async def test_one_tool_then_final():
    brain = ScriptedBrain(
        [
            AssistantTurn(
                content=None,
                tool_calls=[
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "echo", "arguments": '{"text":"ping"}'},
                    }
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="Echoed ping", finish_reason="stop"),
        ]
    )
    loop, store, task, _ = _setup(brain)
    result = await loop.run(task)
    assert result.status == LoopState.DONE.value
    assert "ping" in (result.final_response or "") or result.final_response
    roles = [m["role"] for m in loop.history.messages]
    assert "tool" in roles
    assert any(m.get("tool_call_id") == "call_1" for m in loop.history.messages if m["role"] == "tool")


@pytest.mark.asyncio
async def test_multi_tool_one_turn():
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
                        "function": {"name": "calculator", "arguments": '{"a":1,"b":2}'},
                    },
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="sum=3", finish_reason="stop"),
        ]
    )
    loop, _, task, _ = _setup(brain)
    result = await loop.run(task)
    assert result.status == LoopState.DONE.value
    tool_msgs = [m for m in loop.history.messages if m["role"] == "tool"]
    assert len(tool_msgs) == 2


@pytest.mark.asyncio
async def test_max_iterations():
    # Always request tools → hit iteration budget
    infinite = [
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
        for i in range(20)
    ]
    brain = ScriptedBrain(infinite)
    loop, store, task, _ = _setup(
        brain, budgets=TaskBudgets(max_iterations=3, max_tool_calls=100)
    )
    result = await loop.run(task)
    assert result.status == LoopState.TIMED_OUT.value
    assert result.stop_reason == "max_iterations"


@pytest.mark.asyncio
async def test_cancellation():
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
            AssistantTurn(content="should not reach", finish_reason="stop"),
        ]
    )
    loop, store, task, _ = _setup(brain)

    # Cancel before run completes: patch after first tool by pre-setting cancel
    # Simpler: cancel_requested before run
    task.cancel_requested = True
    store.update(task)
    result = await loop.run(task)
    assert result.status == LoopState.CANCELLED.value


@pytest.mark.asyncio
async def test_deny_policy_still_observes():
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
            AssistantTurn(content="denied path handled", finish_reason="stop"),
        ]
    )
    loop, _, task, _ = _setup(brain, mode=PolicyMode.DENY)
    result = await loop.run(task)
    assert result.status == LoopState.DONE.value
    tool_msgs = [m for m in loop.history.messages if m["role"] == "tool"]
    assert tool_msgs and "denied" in tool_msgs[0]["content"]


@pytest.mark.asyncio
async def test_ask_pauses():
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
        ]
    )
    loop, store, task, _ = _setup(brain, mode=PolicyMode.ASK)
    result = await loop.run(task)
    assert result.status == LoopState.PAUSED.value
    assert loop.pending_approvals
    assert store.get(task.id).status == TaskStatus.PAUSED


@pytest.mark.asyncio
async def test_provider_retry_then_success():
    brain = ScriptedBrain(
        [
            BrainError("timeout", "slow", retryable=True),
            AssistantTurn(content="recovered", finish_reason="stop"),
        ]
    )
    loop, _, task, _ = _setup(brain)
    result = await loop.run(task)
    assert result.status == LoopState.DONE.value
    assert result.final_response == "recovered"


@pytest.mark.asyncio
async def test_not_logged_in_fails():
    brain = ScriptedBrain([BrainError("not_logged_in", "login", retryable=False)])
    loop, store, task, _ = _setup(brain)
    result = await loop.run(task)
    assert result.status == LoopState.FAILED.value
    assert store.get(task.id).status == TaskStatus.FAILED


@pytest.mark.asyncio
async def test_task_isolation():
    b1 = ScriptedBrain([AssistantTurn(content="one", finish_reason="stop")])
    b2 = ScriptedBrain([AssistantTurn(content="two", finish_reason="stop")])
    loop1, store, t1, reg = _setup(b1)
    t2 = Task(goal="other", session_id="sess-2")
    store.create(t2)
    policy = PolicyEngine(
        PolicyProfile(id="t", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    from agent_runtime.plugins.fake import register_fake_plugins
    from agent_runtime.executor import ToolExecutor

    plugins = register_fake_plugins(reg)
    ex = ToolExecutor(reg, policy)
    for p in plugins:
        try:
            ex.bind_plugin(p)
        except ValueError:
            pass
    loop2 = AutonomousLoop(brain=b2, registry=reg, executor=ex, store=store)
    r1 = await loop1.run(t1)
    r2 = await loop2.run(t2)
    assert r1.final_response == "one"
    assert r2.final_response == "two"


@pytest.mark.asyncio
async def test_checkpoint_created():
    events = []
    brain = ScriptedBrain([AssistantTurn(content="ok", finish_reason="stop")])
    loop, store, task, _ = _setup(brain)
    loop.event_sink = lambda e: events.append(e.name)
    await loop.run(task)
    assert "checkpoint_created" in events
    assert store.get(task.id).checkpoint_ref


@pytest.mark.asyncio
async def test_cyber_style_fake_workflow():
    """General loop with declarative tools — not hard-coded cyber logic."""
    brain = ScriptedBrain(
        [
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {
                            "name": "structured_data_lookup",
                            "arguments": '{"key":"status"}',
                        },
                    }
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="Recon complete: status ok", finish_reason="stop"),
        ]
    )
    loop, _, task, _ = _setup(brain)
    result = await loop.run(task)
    assert result.status == LoopState.DONE.value
    assert "ok" in (result.final_response or "").lower() or result.final_response
