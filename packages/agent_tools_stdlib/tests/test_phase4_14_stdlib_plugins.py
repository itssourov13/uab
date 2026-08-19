"""Phase 4.14: stdlib real tool plugins (local fixtures only)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

# Ensure agent_runtime + stdlib on path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "agent_runtime" / "src"))
sys.path.insert(0, str(ROOT / "agent_tools_stdlib" / "src"))

from agent_runtime.executor import ToolExecutor
from agent_runtime.policy import (
    PolicyEngine,
    PolicyMode,
    PolicyProfile,
    ScopeConfig,
    ToolPolicy,
)
from agent_runtime.tools import ToolRegistry
from agent_tools_stdlib.echo_local import EchoLocalPlugin
from agent_tools_stdlib.http_client import HttpRequestPlugin
from agent_tools_stdlib.registry import register_stdlib_plugins
from agent_tools_stdlib.terminal import TerminalExecPlugin


def _exec(mode=PolicyMode.FULL_ALLOW, scope=None, perms=None, risk_allow=None):
    reg = ToolRegistry()
    plugins = register_stdlib_plugins(reg)
    # tighten terminal roots to cwd for tests
    for i, p in enumerate(plugins):
        if isinstance(p, TerminalExecPlugin):
            plugins[i] = TerminalExecPlugin(allowed_roots=[str(Path.cwd())], default_timeout_s=5)
            if reg.contains("terminal_exec"):
                pass  # already registered
    policy = PolicyEngine(
        PolicyProfile(
            id="t",
            mode=mode,
            tool_policy=ToolPolicy(all_registered=True),
            allowed_permissions=tuple(perms or ("process:exec", "network:out", "fs:read")),
            allowed_risk_classes=tuple(
                risk_allow or ("read", "exec", "network", "write", "browser", "destructive")
            ),
            scope=scope or ScopeConfig(),
        ),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    for p in plugins:
        if reg.contains(p.tool_spec.name):
            try:
                ex.bind_plugin(p)
            except ValueError:
                # re-bind terminal instance
                if p.tool_spec.name == "terminal_exec":
                    # replace registry? keep first spec
                    ex._plugins[p.tool_spec.name] = p
                else:
                    raise
    return reg, ex


@pytest.mark.asyncio
async def test_register_and_echo():
    reg, ex = _exec()
    assert reg.contains("echo_local")
    assert reg.contains("terminal_exec")
    assert reg.contains("http_request")
    r = await ex.execute(tool_name="echo_local", arguments={"text": "hi"})
    assert r.ok
    assert r.output["echo"] == "hi"


@pytest.mark.asyncio
async def test_deny_blocks_terminal():
    reg, ex = _exec(mode=PolicyMode.DENY)
    r = await ex.execute(tool_name="terminal_exec", arguments={"argv": [sys.executable, "-c", "print(1)"]})
    assert r.status.value == "denied"


@pytest.mark.asyncio
async def test_ask_blocks():
    reg, ex = _exec(mode=PolicyMode.ASK)
    r = await ex.execute(tool_name="echo_local", arguments={"text": "x"})
    assert r.status.value == "approval_required"


@pytest.mark.asyncio
async def test_terminal_exec_python():
    reg, ex = _exec()
    r = await ex.execute(
        tool_name="terminal_exec",
        arguments={"argv": [sys.executable, "-c", "print('ok')"]},
    )
    assert r.ok
    assert r.output["exit_code"] == 0
    assert "ok" in r.output["stdout"]


@pytest.mark.asyncio
async def test_terminal_timeout():
    reg = ToolRegistry()
    plugins = register_stdlib_plugins(reg)
    term = TerminalExecPlugin(allowed_roots=[str(Path.cwd())], default_timeout_s=0.05)
    policy = PolicyEngine(
        PolicyProfile(
            id="t",
            mode=PolicyMode.FULL_ALLOW,
            tool_policy=ToolPolicy(all_registered=True),
            allowed_permissions=("process:exec",),
            allowed_risk_classes=("exec", "read", "network"),
        ),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    for p in plugins:
        if p.tool_spec.name != "terminal_exec":
            ex.bind_plugin(p)
    ex._plugins["terminal_exec"] = term
    r = await ex.execute(
        tool_name="terminal_exec",
        arguments={"argv": [sys.executable, "-c", "import time; time.sleep(2)"]},
    )
    # executor wraps plugin TimeoutError as plugin_error or timeout
    assert r.status.value in ("timeout", "error")


@pytest.mark.asyncio
async def test_permission_enforcement():
    reg = ToolRegistry()
    register_stdlib_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(
            id="t",
            mode=PolicyMode.FULL_ALLOW,
            tool_policy=ToolPolicy(all_registered=True),
            allowed_permissions=("fs:read",),  # no process:exec
            allowed_risk_classes=("exec", "read"),
        ),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    r = await ex.execute(tool_name="terminal_exec", arguments={"argv": ["true"]})
    assert r.status.value == "denied"
    assert r.error_code == "permission_denied"


@pytest.mark.asyncio
async def test_scope_enforcement_http():
    reg = ToolRegistry()
    plugins = register_stdlib_plugins(reg)
    policy = PolicyEngine(
        PolicyProfile(
            id="t",
            mode=PolicyMode.FULL_ALLOW,
            tool_policy=ToolPolicy(all_registered=True),
            allowed_permissions=("network:out",),
            allowed_risk_classes=("network",),
            scope=ScopeConfig(hosts=("127.0.0.1",)),
        ),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    for p in plugins:
        ex.bind_plugin(p)
    r = await ex.execute(
        tool_name="http_request",
        arguments={"url": "https://example.com/"},
    )
    assert r.status.value == "denied"
    assert r.error_code == "scope_denied"


@pytest.mark.asyncio
async def test_unknown_tool():
    reg, ex = _exec()
    r = await ex.execute(tool_name="nmap", arguments={"host": "1.1.1.1"})
    assert r.error_code == "unknown_tool"


def test_toolspec_openai_shape():
    reg = ToolRegistry()
    register_stdlib_plugins(reg)
    tools = reg.to_openai_tools()
    names = {t["function"]["name"] for t in tools}
    assert "terminal_exec" in names
    assert "http_request" in names
