"""Phase 4.8: ToolExecutor + fake plugins."""

from __future__ import annotations

import asyncio
import subprocess
from typing import Any

import pytest

from agent_runtime.executor import (
    PluginContext,
    PluginResult,
    ToolExecutor,
    ToolPlugin,
    ToolResultStatus,
)
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import (
    BudgetConfig,
    PolicyEngine,
    PolicyMode,
    PolicyProfile,
    ScopeConfig,
    TaskPolicyContext,
    ToolPolicy,
)
from agent_runtime.tools import ToolRegistry, ToolSpec


def _full_allow(reg: ToolRegistry) -> ToolExecutor:
    plugins = register_fake_plugins(reg)
    eng = PolicyEngine(
        PolicyProfile(
            id="fa",
            mode=PolicyMode.FULL_ALLOW,
            tool_policy=ToolPolicy(all_registered=True),
            allowed_permissions=("fs:read",),
        ),
        reg,
    )
    ex = ToolExecutor(reg, eng)
    for p in plugins:
        ex.bind_plugin(p)
    return ex


@pytest.mark.asyncio
async def test_echo_success():
    reg = ToolRegistry()
    ex = _full_allow(reg)
    r = await ex.execute(tool_name="echo", arguments={"text": "hi"}, tool_call_id="c1")
    assert r.ok and r.output == "hi"


@pytest.mark.asyncio
async def test_calculator():
    reg = ToolRegistry()
    ex = _full_allow(reg)
    r = await ex.execute(tool_name="calculator", arguments={"a": 2, "b": 3})
    assert r.ok and r.output == 5


@pytest.mark.asyncio
async def test_structured_lookup():
    reg = ToolRegistry()
    ex = _full_allow(reg)
    r = await ex.execute(tool_name="structured_data_lookup", arguments={"key": "version"})
    assert r.ok and "uab-ref" in str(r.output)


@pytest.mark.asyncio
async def test_unknown_tool():
    reg = ToolRegistry()
    ex = _full_allow(reg)
    r = await ex.execute(tool_name="nope", arguments={})
    assert r.status == ToolResultStatus.DENIED
    assert r.error_code == "unknown_tool"


@pytest.mark.asyncio
async def test_deny_mode():
    reg = ToolRegistry()
    plugins = register_fake_plugins(reg)
    eng = PolicyEngine(
        PolicyProfile(id="d", mode=PolicyMode.DENY, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, eng)
    for p in plugins:
        ex.bind_plugin(p)
    r = await ex.execute(tool_name="echo", arguments={"text": "x"})
    assert r.status == ToolResultStatus.DENIED


@pytest.mark.asyncio
async def test_ask_does_not_execute():
    reg = ToolRegistry()
    plugins = register_fake_plugins(reg)
    eng = PolicyEngine(
        PolicyProfile(id="a", mode=PolicyMode.ASK, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, eng)
    for p in plugins:
        ex.bind_plugin(p)
    r = await ex.execute(tool_name="echo", arguments={"text": "x"})
    assert r.status == ToolResultStatus.APPROVAL_REQUIRED


@pytest.mark.asyncio
async def test_invalid_arguments():
    reg = ToolRegistry()
    ex = _full_allow(reg)
    r = await ex.execute(tool_name="echo", arguments={})
    assert r.error_code == "invalid_arguments"
    assert r.status == ToolResultStatus.ERROR


@pytest.mark.asyncio
async def test_plugin_not_found():
    reg = ToolRegistry()
    reg.register(
        ToolSpec.create(
            "echo",
            parameters={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            risk_class="read",
        )
    )
    eng = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, eng)
    r = await ex.execute(tool_name="echo", arguments={"text": "x"})
    assert r.error_code == "plugin_not_found"


@pytest.mark.asyncio
async def test_plugin_error():
    reg = ToolRegistry()

    class Boom(ToolPlugin):
        @property
        def plugin_id(self):
            return "boom"

        @property
        def tool_spec(self):
            return ToolSpec.create("boom", risk_class="read")

        async def execute(self, arguments, context):
            raise RuntimeError("crash")

    p = Boom()
    reg.register(p.tool_spec)
    eng = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, eng)
    ex.bind_plugin(p)
    r = await ex.execute(tool_name="boom", arguments={})
    assert r.status == ToolResultStatus.ERROR
    assert r.error_code == "plugin_error"


@pytest.mark.asyncio
async def test_plugin_timeout():
    reg = ToolRegistry()

    class Slow(ToolPlugin):
        @property
        def plugin_id(self):
            return "slow"

        @property
        def tool_spec(self):
            return ToolSpec.create("slow", risk_class="read", default_timeout_s=0.05)

        async def execute(self, arguments, context):
            await asyncio.sleep(2)
            return PluginResult(output="late")

    p = Slow()
    reg.register(p.tool_spec)
    eng = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, eng)
    ex.bind_plugin(p)
    r = await ex.execute(tool_name="slow", arguments={})
    assert r.status == ToolResultStatus.TIMEOUT


@pytest.mark.asyncio
async def test_scope_denied():
    reg = ToolRegistry()
    plugins = register_fake_plugins(reg)
    # add a network-like fake with host arg - reuse echo won't have host scope
    # use calculator with host in args - scope extract may not trigger without host key
    # register custom
    from agent_runtime.plugins.fake import EchoPlugin
    # Build tool with host in schema - use structured via custom
    spec = ToolSpec.create(
        "probe",
        parameters={"type": "object", "properties": {"host": {"type": "string"}}, "required": ["host"]},
        risk_class="network",
        permissions=["network:out"],
    )
    reg.register(spec)

    class Probe(ToolPlugin):
        @property
        def plugin_id(self):
            return "probe"

        @property
        def tool_spec(self):
            return spec

        async def execute(self, arguments, context):
            return PluginResult(output="ok")

    eng = PolicyEngine(
        PolicyProfile(
            id="p",
            mode=PolicyMode.FULL_ALLOW,
            tool_policy=ToolPolicy(all_registered=True),
            allowed_permissions=("network:out",),
            scope=ScopeConfig(hosts=("10.0.0.1",)),
        ),
        reg,
    )
    ex = ToolExecutor(reg, eng)
    ex.bind_plugin(Probe())
    r = await ex.execute(tool_name="probe", arguments={"host": "8.8.8.8"})
    assert r.status == ToolResultStatus.DENIED
    assert r.error_code == "scope_denied"


@pytest.mark.asyncio
async def test_budget_denied():
    reg = ToolRegistry()
    ex = _full_allow(reg)
    r = await ex.execute(
        tool_name="echo",
        arguments={"text": "x"},
        task_context=TaskPolicyContext(tool_call_count=999),
    )
    # budget only if profile has budgets - update profile
    eng = PolicyEngine(
        PolicyProfile(
            id="p",
            mode=PolicyMode.FULL_ALLOW,
            tool_policy=ToolPolicy(all_registered=True),
            budgets=BudgetConfig(max_tool_calls=1),
        ),
        reg,
    )
    ex2 = ToolExecutor(reg, eng)
    for p in register_fake_plugins(reg):
        try:
            ex2.bind_plugin(p)
        except ValueError:
            pass
    # re-bind
    from agent_runtime.plugins.fake import EchoPlugin
    if not reg.contains("echo"):
        register_fake_plugins(reg)
    plugins = register_fake_plugins(ToolRegistry())
    reg3 = ToolRegistry()
    plugs = register_fake_plugins(reg3)
    eng3 = PolicyEngine(
        PolicyProfile(
            id="p",
            mode=PolicyMode.FULL_ALLOW,
            tool_policy=ToolPolicy(all_registered=True),
            budgets=BudgetConfig(max_tool_calls=1),
        ),
        reg3,
    )
    ex3 = ToolExecutor(reg3, eng3)
    for p in plugs:
        ex3.bind_plugin(p)
    r = await ex3.execute(
        tool_name="echo",
        arguments={"text": "x"},
        task_context=TaskPolicyContext(tool_call_count=1),
    )
    assert r.status == ToolResultStatus.DENIED
    assert r.error_code == "budget_denied"


@pytest.mark.asyncio
async def test_registry_unchanged():
    reg = ToolRegistry()
    names_before = reg.names()
    ex = _full_allow(reg)
    await ex.execute(tool_name="echo", arguments={"text": "x"})
    assert "echo" in reg.names()
    assert reg.get("echo") is not None


@pytest.mark.asyncio
async def test_no_subprocess(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("no subprocess")

    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)
    reg = ToolRegistry()
    ex = _full_allow(reg)
    r = await ex.execute(tool_name="echo", arguments={"text": "ok"})
    assert r.ok


@pytest.mark.asyncio
async def test_sequential_multiple():
    reg = ToolRegistry()
    ex = _full_allow(reg)
    r1 = await ex.execute(tool_name="echo", arguments={"text": "a"})
    r2 = await ex.execute(tool_name="calculator", arguments={"a": 1, "b": 1})
    assert r1.ok and r2.ok and r2.output == 2
