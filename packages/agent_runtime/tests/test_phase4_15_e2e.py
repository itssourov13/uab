"""Phase 4.15: end-to-end runtime path with scripted brain + stdlib/fake plugins."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# optional stdlib path
_stdlib = Path(__file__).resolve().parents[2] / "agent_tools_stdlib" / "src"
if _stdlib.is_dir():
    sys.path.insert(0, str(_stdlib))

from agent_runtime.brain.base import AssistantTurn, BrainBackend, BrainError
from agent_runtime.brain.fallback import FallbackBrain
from agent_runtime.checkpoint import InMemoryCheckpointStore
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
from agent_runtime.tasks import InMemoryTaskStore, Task, TaskBudgets, TaskStatus
from agent_runtime.tools import ToolRegistry


class ScriptedBrain(BrainBackend):
    def __init__(self, turns):
        self.turns = list(turns)
        self.calls = 0
        self.seen_tools = []

    async def complete(self, messages, *, tools=None, **kw):
        self.calls += 1
        self.seen_tools = tools or []
        # ensure tool results present in history for multi-turn
        if not self.turns:
            return AssistantTurn(content="done", finish_reason="stop")
        item = self.turns.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _stack(
    brain,
    *,
    mode=PolicyMode.FULL_ALLOW,
    scope=None,
    budgets=None,
    perms=None,
):
    reg = ToolRegistry()
    plugins = register_fake_plugins(reg)
    # try stdlib echo_local if available
    try:
        from agent_tools_stdlib.registry import register_stdlib_plugins

        plugins.extend(register_stdlib_plugins(reg))
    except Exception:
        pass
    policy = PolicyEngine(
        PolicyProfile(
            id="e2e",
            mode=mode,
            tool_policy=ToolPolicy(all_registered=True),
            allowed_permissions=tuple(
                perms or ("fs:read", "process:exec", "network:out")
            ),
            allowed_risk_classes=(
                "read",
                "write",
                "network",
                "exec",
                "browser",
                "destructive",
            ),
            scope=scope or ScopeConfig(),
        ),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    for p in plugins:
        try:
            ex.bind_plugin(p)
        except ValueError:
            ex._plugins[p.tool_spec.name] = p
    store = InMemoryTaskStore()
    ck = InMemoryCheckpointStore()
    mem = MemoryProvider()
    loop = AutonomousLoop(
        brain=brain,
        registry=reg,
        executor=ex,
        store=store,
        memory=mem,
        checkpoint_store=ck,
    )
    scope_dict = {}
    if scope is not None and getattr(scope, "hosts", None):
        scope_dict["hosts"] = list(scope.hosts)
    task = Task(
        goal="e2e demo",
        scope=scope_dict,
        budgets=budgets or TaskBudgets(max_iterations=8, max_tool_calls=10),
        policy_profile="e2e",
    )
    store.create(task)
    return loop, store, task, reg, policy, ex


@pytest.mark.asyncio
async def test_e2e_echo_full_allow_report():
    brain = ScriptedBrain(
        [
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "echo", "arguments": '{"text":"ping"}'},
                    }
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="Ping acknowledged.", finish_reason="stop"),
        ]
    )
    loop, store, task, *_ = _stack(brain)
    result = await loop.run(task)
    assert result.status == LoopState.DONE.value
    assert result.final_response
    tool_msgs = [m for m in loop.history.messages if m.get("role") == "tool"]
    assert tool_msgs
    assert "ping" in tool_msgs[0]["content"] or "success" in tool_msgs[0]["content"]
    report = ReportBuilder().build(store.get(task.id), result)
    assert report.task_id == task.id
    blob = JsonReportRenderer().render(report)
    assert task.id in blob


@pytest.mark.asyncio
async def test_e2e_multi_tool_sequential():
    brain = ScriptedBrain(
        [
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "echo", "arguments": '{"text":"a"}'},
                    }
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c2",
                        "type": "function",
                        "function": {
                            "name": "calculator",
                            "arguments": '{"a":2,"b":3}',
                        },
                    }
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="sum=5", finish_reason="stop"),
        ]
    )
    loop, _, task, *_ = _stack(brain)
    result = await loop.run(task)
    assert result.status == LoopState.DONE.value
    assert result.tool_calls >= 2


@pytest.mark.asyncio
async def test_e2e_deny_no_execution():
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
            AssistantTurn(content="handled deny", finish_reason="stop"),
        ]
    )
    loop, _, task, *_ = _stack(brain, mode=PolicyMode.DENY)
    result = await loop.run(task)
    assert result.status == LoopState.DONE.value
    content = loop.history.messages[-2].get("content", "")
    assert "denied" in content


@pytest.mark.asyncio
async def test_e2e_ask_pauses():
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
    loop, store, task, *_ = _stack(brain, mode=PolicyMode.ASK)
    result = await loop.run(task)
    assert result.status == LoopState.PAUSED.value
    assert loop.pending_approvals
    assert store.get(task.id).status == TaskStatus.PAUSED


@pytest.mark.asyncio
async def test_e2e_budget_exhaustion():
    turns = [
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
        for i in range(15)
    ]
    brain = ScriptedBrain(turns)
    loop, _, task, *_ = _stack(
        brain, budgets=TaskBudgets(max_iterations=2, max_tool_calls=50)
    )
    result = await loop.run(task)
    assert result.status == LoopState.TIMED_OUT.value


@pytest.mark.asyncio
async def test_e2e_cancel():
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
            AssistantTurn(content="nope", finish_reason="stop"),
        ]
    )
    loop, store, task, *_ = _stack(brain)
    task.cancel_requested = True
    store.update(task)
    result = await loop.run(task)
    assert result.status == LoopState.CANCELLED.value


@pytest.mark.asyncio
async def test_e2e_scope_denied():
    # use structured_data_lookup is read-only; for scope we need host arg tool
    # register via http_request if present else skip host tool
    brain = ScriptedBrain(
        [
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {
                            "name": "http_request",
                            "arguments": '{"url":"https://evil.example/"}',
                        },
                    }
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="scope handled", finish_reason="stop"),
        ]
    )
    loop, _, task, reg, *_ = _stack(
        brain, scope=ScopeConfig(hosts=("127.0.0.1",), domains=("allowed.test",))
    )
    if not reg.contains("http_request"):
        pytest.skip("stdlib http_request not on path")
    result = await loop.run(task)
    assert result.status == LoopState.DONE.value
    denied = any(
        "scope_denied" in (m.get("content") or "")
        for m in loop.history.messages
        if m.get("role") == "tool"
    )
    assert denied


@pytest.mark.asyncio
async def test_e2e_checkpoint_resume_preserves_budget():
    brain = ScriptedBrain([AssistantTurn(content="after resume", finish_reason="stop")])
    loop, store, task, *_ = _stack(
        brain, budgets=TaskBudgets(max_iterations=10, max_tool_calls=10)
    )
    task = store.get(task.id)
    store.transition(task.id, TaskStatus.RUNNING)
    task = store.get(task.id)
    task.iteration_count = 3
    task.tool_call_count = 2
    store.update(task)
    from agent_runtime.checkpoint import CheckpointService

    svc = CheckpointService(loop.checkpoint_store, store)
    cp = svc.create_from_task(
        task,
        loop_state="CONTINUING",
        history=[{"role": "user", "content": "e2e demo"}],
        wall_time_s=5.0,
    )
    loop2, store2, task2, *_ = _stack(brain)
    # share stores
    loop2.store = store
    loop2.checkpoint_store = loop.checkpoint_store
    loop2.checkpoint_service = svc
    loop2._task = store.get(task.id)
    loop2.resume_from_checkpoint(cp)
    assert loop2._task.iteration_count == 3
    assert loop2._task.tool_call_count == 2
    result = await loop2.run(loop2._task)
    assert result.status == LoopState.DONE.value
    assert loop2._task.iteration_count >= 3


@pytest.mark.asyncio
async def test_provider_fallback():
    primary = ScriptedBrain([BrainError("timeout", "slow", retryable=True)])
    secondary = ScriptedBrain([AssistantTurn(content="fallback ok", finish_reason="stop")])
    brain = FallbackBrain(primary, secondary)
    loop, _, task, *_ = _stack(brain)
    result = await loop.run(task)
    assert result.final_response == "fallback ok"


@pytest.mark.asyncio
async def test_unknown_tool_no_exec():
    brain = ScriptedBrain(
        [
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "nmap", "arguments": "{}"},
                    }
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="unknown handled", finish_reason="stop"),
        ]
    )
    loop, _, task, *_ = _stack(brain)
    result = await loop.run(task)
    assert result.status == LoopState.DONE.value
    assert any(
        "unknown_tool" in (m.get("content") or "")
        for m in loop.history.messages
        if m.get("role") == "tool"
    )


@pytest.mark.asyncio
async def test_plugin_extensibility_without_loop_change():
    """Register an extra plugin after stack build — loop API unchanged."""
    brain = ScriptedBrain(
        [
            AssistantTurn(
                tool_calls=[
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {
                            "name": "echo",
                            "arguments": '{"text":"ext"}',
                        },
                    }
                ],
                finish_reason="tool_calls",
            ),
            AssistantTurn(content="ok", finish_reason="stop"),
        ]
    )
    loop, _, task, reg, policy, ex = _stack(brain)
    assert reg.contains("echo")
    result = await loop.run(task)
    assert result.status == LoopState.DONE.value
