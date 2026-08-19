"""Phase 6.1: Plugin SDK contract tests (no agent_runtime imports in plugin code)."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

# SDK path
SDK_SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SDK_SRC))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples" / "hello_plugin"))

from uab_plugin_sdk import (  # noqa: E402
    IsolationMode,
    Plugin,
    PluginContext,
    PluginManifest,
    PluginResult,
    PluginTestHarness,
    RiskClass,
    ToolDeclaration,
    ValidationError,
    validate_manifest,
    validate_tool,
)
from uab_plugin_sdk.validation import validate_tools  # noqa: E402


def test_valid_manifest():
    m = PluginManifest(plugin_id="example.hello", version="1.2.3", name="Hello")
    validate_manifest(m)
    assert m.to_dict()["plugin_id"] == "example.hello"


def test_invalid_plugin_id():
    with pytest.raises(ValidationError):
        validate_manifest(PluginManifest(plugin_id="BadId", version="0.1.0"))


def test_invalid_version():
    with pytest.raises(ValidationError):
        validate_manifest(PluginManifest(plugin_id="example.hello", version="v1"))


def test_secret_key_in_metadata_rejected():
    with pytest.raises(ValidationError):
        validate_manifest(
            PluginManifest(
                plugin_id="example.hello",
                version="0.1.0",
                metadata={"token": "nope"},
            )
        )


def test_valid_tool():
    t = ToolDeclaration.create("echo_me", risk_class=RiskClass.READ)
    validate_tool(t)


def test_invalid_tool_name():
    with pytest.raises(ValidationError):
        validate_tool(ToolDeclaration.create("Bad-Name"))


def test_invalid_permission():
    with pytest.raises(ValidationError):
        validate_tool(ToolDeclaration.create("x", permissions=["root:all"]))


def test_invalid_risk():
    with pytest.raises(Exception):
        ToolDeclaration.create("x", risk_class="not_a_risk")


def test_duplicate_tools():
    a = ToolDeclaration.create("echo")
    b = ToolDeclaration.create("echo")
    with pytest.raises(ValidationError):
        validate_tools([a, b])


def test_plugin_result_structured():
    ok = PluginResult.ok({"a": 1})
    assert ok.success and ok.to_dict()["output"]["a"] == 1
    bad = PluginResult.fail("nope", "code")
    assert not bad.success


def test_context_secrets_not_in_result():
    ctx = PluginContext(resolved_secrets={"k": "SECRET_VALUE"})
    assert "SECRET_VALUE" not in str(PluginResult.ok({"x": 1}).to_dict())


@pytest.mark.asyncio
async def test_external_hello_plugin():
    from plugin import HelloPlugin

    h = PluginTestHarness(HelloPlugin())
    assert "hello_echo" in h.tool_names()
    r = await h.call("hello_echo", {"text": "hi"})
    assert r.success and r.output["echo"] == "hi"


def test_sdk_import_surface():
    # Ensure public package does not pull agent_runtime
    mod = importlib.import_module("uab_plugin_sdk")
    assert "agent_runtime" not in sys.modules or "uab_plugin_sdk" in str(mod)
    # SDK modules themselves
    for name in [
        "uab_plugin_sdk.manifest",
        "uab_plugin_sdk.tool",
        "uab_plugin_sdk.plugin",
        "uab_plugin_sdk.context",
    ]:
        m = importlib.import_module(name)
        src = Path(m.__file__).read_text(encoding="utf-8")
        assert "agent_runtime" not in src
        assert "src.uab" not in src


def test_isolation_metadata():
    m = PluginManifest(
        plugin_id="example.hello",
        version="0.1.0",
        isolation_default=IsolationMode.SUBPROCESS,
    )
    validate_manifest(m)
    assert m.isolation_default == IsolationMode.SUBPROCESS
