"""Phase 4.13: Runtime Control API."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from agent_runtime.api import RuntimeHub, create_control_app
from agent_runtime.brain.base import AssistantTurn, BrainBackend
from agent_runtime.executor import ToolExecutor
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import PolicyEngine, PolicyMode, PolicyProfile, ToolPolicy
from agent_runtime.tools import ToolRegistry


class ScriptedBrain(BrainBackend):
    def __init__(self, turns=None):
        self.turns = list(turns or [AssistantTurn(content="done", finish_reason="stop")])

    async def complete(self, messages, **kw):
        await asyncio.sleep(0)  # yield
        if not self.turns:
            return AssistantTurn(content="done", finish_reason="stop")
        return self.turns.pop(0)


def _hub(token=None, mode=PolicyMode.FULL_ALLOW):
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
    hub = RuntimeHub(
        registry=reg,
        policy=policy,
        executor=ex,
        brain=ScriptedBrain(),
    )
    app = create_control_app(hub, api_token=token)
    return hub, app


def test_auth_required():
    _, app = _hub(token="secret")
    c = TestClient(app)
    r = c.post("/agent/v1/tasks", json={"goal": "x"})
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "authentication_failed"


def test_auth_success_create_list_get():
    _, app = _hub(token="secret")
    c = TestClient(app)
    h = {"Authorization": "Bearer secret"}
    r = c.post("/agent/v1/tasks", headers=h, json={"goal": "demo", "scope": {"hosts": ["10.0.0.1"]}})
    assert r.status_code == 200
    tid = r.json()["task_id"]
    assert r.json()["status"] == "created"
    r2 = c.get("/agent/v1/tasks", headers=h)
    assert any(t["task_id"] == tid for t in r2.json())
    r3 = c.get(f"/agent/v1/tasks/{tid}", headers=h)
    assert r3.json()["goal"] == "demo"


def test_missing_task():
    _, app = _hub()
    c = TestClient(app)
    assert c.get("/agent/v1/tasks/nope").status_code == 404


def test_start_returns_quickly():
    _, app = _hub()
    c = TestClient(app)
    tid = c.post("/agent/v1/tasks", json={"goal": "g"}).json()["task_id"]
    r = c.post(f"/agent/v1/tasks/{tid}/start")
    assert r.status_code == 200
    # should not hang for long brain work


def test_cancel_pause():
    _, app = _hub()
    c = TestClient(app)
    tid = c.post("/agent/v1/tasks", json={"goal": "g"}).json()["task_id"]
    c.post(f"/agent/v1/tasks/{tid}/start")
    assert c.post(f"/agent/v1/tasks/{tid}/pause").status_code == 200
    assert c.post(f"/agent/v1/tasks/{tid}/cancel").status_code == 200


def test_approvals_empty():
    _, app = _hub()
    c = TestClient(app)
    tid = c.post("/agent/v1/tasks", json={"goal": "g"}).json()["task_id"]
    r = c.get(f"/agent/v1/tasks/{tid}/approvals")
    assert r.status_code == 200
    assert r.json() == []


def test_api_version_path():
    _, app = _hub()
    c = TestClient(app)
    assert c.get("/agent/v1/health").json()["status"] == "ok"


def test_task_isolation():
    hub, app = _hub()
    c = TestClient(app)
    a = c.post("/agent/v1/tasks", json={"goal": "A"}).json()["task_id"]
    b = c.post("/agent/v1/tasks", json={"goal": "B"}).json()["task_id"]
    assert hub.get_task(a).goal == "A"
    assert hub.get_task(b).goal == "B"


def test_no_direct_tool_on_create():
    # Creating a task must not touch executor side effects beyond registry existence
    hub, app = _hub()
    c = TestClient(app)
    c.post("/agent/v1/tasks", json={"goal": "run all tools"})
    # no assertion on execution — hub states only have created tasks
    assert all(st.run_task is None for st in hub.states.values())
