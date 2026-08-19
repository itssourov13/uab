"""Phase 6.2: discovery, enable/disable, compatibility, brain visibility."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "uab_plugin_sdk" / "src"))
sys.path.insert(
    0, str(Path(__file__).resolve().parents[2] / "uab_plugin_sdk" / "examples" / "hello_plugin")
)

from agent_runtime.executor import ToolExecutor
from agent_runtime.plugins.discovery import PluginConfig, PluginLoader
from agent_runtime.policy import PolicyEngine, PolicyMode, PolicyProfile, ToolPolicy
from agent_runtime.tools import ToolRegistry
from plugin import HelloPlugin
from uab_plugin_sdk import IsolationMode, PluginManifest, RiskClass, ToolDeclaration, Plugin, PluginContext, PluginResult


class IncompatPlugin(Plugin):
    @property
    def manifest(self):
        return PluginManifest(
            plugin_id="example.incompat",
            version="0.1.0",
            min_runtime_version="99.0.0",
            provides=["nope"],
        )

    def tools(self):
        return [ToolDeclaration.create("nope", risk_class=RiskClass.READ)]

    async def execute(self, tool_name, arguments, context):
        return PluginResult.ok({})


def test_enable_registers_hello():
    reg = ToolRegistry()
    loader = PluginLoader(reg, PluginConfig(enabled=["example.hello"]))
    rec = loader.register_sdk_plugin(HelloPlugin())
    assert rec.status == "registered"
    assert reg.contains("hello_echo")
    tools = loader.openai_tools_for_brain(
        PolicyEngine(
            PolicyProfile(id="p", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
            reg,
        )
    )
    names = {t["function"]["name"] for t in tools}
    assert "hello_echo" in names


def test_disabled_not_registered():
    reg = ToolRegistry()
    loader = PluginLoader(reg, PluginConfig(enabled=[], disabled=["example.hello"]))
    rec = loader.register_sdk_plugin(HelloPlugin())
    assert rec.status == "disabled"
    assert not reg.contains("hello_echo")


def test_unknown_not_auto_enabled():
    reg = ToolRegistry()
    loader = PluginLoader(reg, PluginConfig(enabled=[]))  # empty allow-list
    rec = loader.register_sdk_plugin(HelloPlugin())
    assert rec.status == "disabled"


def test_incompatible_rejected():
    reg = ToolRegistry()
    loader = PluginLoader(reg, PluginConfig(enabled=["example.incompat"]))
    rec = loader.register_sdk_plugin(IncompatPlugin())
    assert rec.status == "incompatible"
    assert not reg.contains("nope")


def test_duplicate_tool_rejected():
    reg = ToolRegistry()
    loader = PluginLoader(reg, PluginConfig(enabled=["example.hello", "example.dup"]))
    assert loader.register_sdk_plugin(HelloPlugin()).status == "registered"

    class Dup(Plugin):
        @property
        def manifest(self):
            return PluginManifest(plugin_id="example.dup", version="0.1.0", provides=["hello_echo"])

        def tools(self):
            return [ToolDeclaration.create("hello_echo", risk_class=RiskClass.READ)]

        async def execute(self, tool_name, arguments, context):
            return PluginResult.ok({})

    rec = loader.register_sdk_plugin(Dup())
    assert rec.status == "registration_failed"


@pytest.mark.asyncio
async def test_disabled_is_unknown_tool():
    reg = ToolRegistry()
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    r = await ex.execute(tool_name="hello_echo", arguments={"text": "x"})
    assert r.error_code == "unknown_tool"


@pytest.mark.asyncio
async def test_enabled_still_needs_policy():
    reg = ToolRegistry()
    loader = PluginLoader(reg, PluginConfig(enabled=["example.hello"]))
    loader.register_sdk_plugin(HelloPlugin())
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.DENY, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    loader.bind_executor_plugins(ex)
    r = await ex.execute(tool_name="hello_echo", arguments={"text": "x"})
    assert r.status.value == "denied"


@pytest.mark.asyncio
async def test_enabled_full_allow_executes():
    reg = ToolRegistry()
    loader = PluginLoader(reg, PluginConfig(enabled=["example.hello"]))
    loader.register_sdk_plugin(HelloPlugin())
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.FULL_ALLOW, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    ex = ToolExecutor(reg, policy)
    loader.bind_executor_plugins(ex)
    r = await ex.execute(tool_name="hello_echo", arguments={"text": "hi"})
    assert r.ok and r.output["echo"] == "hi"


def test_deny_mode_hides_from_brain():
    reg = ToolRegistry()
    loader = PluginLoader(reg, PluginConfig(enabled=["example.hello"]))
    loader.register_sdk_plugin(HelloPlugin())
    policy = PolicyEngine(
        PolicyProfile(id="p", mode=PolicyMode.DENY, tool_policy=ToolPolicy(all_registered=True)),
        reg,
    )
    assert loader.openai_tools_for_brain(policy) == []


def test_no_secrets_in_capability_metadata():
    reg = ToolRegistry()
    loader = PluginLoader(reg, PluginConfig(enabled=["example.hello"]))
    loader.register_sdk_plugin(HelloPlugin())
    for t in reg.to_openai_tools():
        assert "secret" not in str(t).lower() or "secret_ref" not in str(t)
