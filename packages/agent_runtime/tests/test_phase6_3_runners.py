"""Phase 6.3: PluginRunner isolation."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "uab_plugin_sdk" / "src"))
sys.path.insert(
    0, str(Path(__file__).resolve().parents[2] / "uab_plugin_sdk" / "examples" / "hello_plugin")
)

from agent_runtime.executor import ToolExecutor
from agent_runtime.isolation import IsolationMode
from agent_runtime.plugins.discovery import PluginConfig, PluginLoader
from agent_runtime.plugins.fake import register_fake_plugins
from agent_runtime.policy import PolicyEngine, PolicyMode, PolicyProfile, ToolPolicy
from agent_runtime.runners import InProcessRunner, SubprocessRunner, get_runner
from agent_runtime.tools import ToolRegistry
from plugin import HelloPlugin


def _ex(mode=PolicyMode.FULL_ALLOW):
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
        try:
            ex.bind_plugin(p)
        except ValueError:
            ex._plugins[p.tool_spec.name] = p
    return reg, policy, ex


@pytest.mark.asyncio
async def test_in_process_echo():
    reg, policy, ex = _ex()
    r = await ex.execute(tool_name="echo", arguments={"text": "hi"})
    assert r.ok


@pytest.mark.asyncio
async def test_deny_never_starts_runner():
    reg, policy, ex = _ex(mode=PolicyMode.DENY)
    r = await ex.execute(tool_name="echo", arguments={"text": "x"})
    assert r.status.value == "denied"


@pytest.mark.asyncio
async def test_ask_never_starts_runner():
    reg, policy, ex = _ex(mode=PolicyMode.ASK)
    r = await ex.execute(tool_name="echo", arguments={"text": "x"})
    assert r.status.value == "approval_required"


@pytest.mark.asyncio
async def test_unsupported_container():
    runner = get_runner(IsolationMode.CONTAINER)
    reg, policy, ex = _ex()
    plugin = ex._plugins["echo"]
    plugin.isolation_mode = IsolationMode.CONTAINER  # type: ignore
    r = await ex.execute(tool_name="echo", arguments={"text": "x"})
    assert r.error_code == "unsupported_isolation"


@pytest.mark.asyncio
async def test_subprocess_hello_sdk():
    reg = ToolRegistry()
    loader = PluginLoader(reg, PluginConfig(enabled=["example.hello"]))
    loader.register_sdk_plugin(HelloPlugin())
    policy = PolicyEngine(
        PolicyProfile(
            id="p",
            mode=PolicyMode.FULL_ALLOW,
            tool_policy=ToolPolicy(all_registered=True),
        ),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    loader.bind_executor_plugins(ex)
    # force subprocess on bound adapter
    for name, p in list(ex._plugins.items()):
        p.isolation_mode = IsolationMode.SUBPROCESS  # type: ignore
    r = await ex.execute(tool_name="hello_echo", arguments={"text": "sub"})
    assert r.ok, r.error_message
    assert r.output["echo"] == "sub"


@pytest.mark.asyncio
async def test_in_process_runner_direct():
    from agent_runtime.executor.plugin import PluginContext

    reg, policy, ex = _ex()
    plugin = ex._plugins["echo"]
    runner = InProcessRunner()
    result = await runner.run(
        plugin,
        tool_name="echo",
        arguments={"text": "a"},
        context=PluginContext(tool_call_id="t"),
        timeout_s=5,
    )
    assert result.output is not None
