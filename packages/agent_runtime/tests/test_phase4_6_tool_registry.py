"""Phase 4.6: ToolSpec + ToolRegistry (declaration only)."""

from __future__ import annotations

import pytest

from agent_runtime.tools import (
    RiskClass,
    ToolRegistrationError,
    ToolRegistry,
    ToolSpec,
)


def _echo() -> ToolSpec:
    return ToolSpec.create(
        "echo",
        description="Echo text",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
        risk_class=RiskClass.READ,
        permissions=["fs:read"],
    )


def test_toolspec_create():
    s = _echo()
    assert s.name == "echo"
    assert s.risk_class == RiskClass.READ
    assert "fs:read" in s.permissions


def test_required_name():
    with pytest.raises(ToolRegistrationError) as ei:
        ToolSpec.create("")
    assert ei.value.code == "invalid_name"


def test_invalid_name_chars():
    with pytest.raises(ToolRegistrationError):
        ToolSpec.create("bad-name!")


def test_risk_class_validation():
    with pytest.raises(ToolRegistrationError) as ei:
        ToolSpec.create("x", risk_class="laser")
    assert ei.value.code == "invalid_risk_class"


def test_permission_validation():
    with pytest.raises(ToolRegistrationError) as ei:
        ToolSpec.create("x", permissions=["root:all"])
    assert ei.value.code == "invalid_permissions"


def test_json_schema_must_be_object():
    with pytest.raises(ToolRegistrationError) as ei:
        ToolSpec.create("x", parameters={"type": "string"})
    assert ei.value.code == "invalid_schema"


def test_register_and_get():
    reg = ToolRegistry()
    reg.register(_echo())
    assert reg.contains("echo")
    assert reg.get("echo").name == "echo"


def test_duplicate_rejected():
    reg = ToolRegistry()
    reg.register(_echo())
    with pytest.raises(ToolRegistrationError) as ei:
        reg.register(_echo())
    assert ei.value.code == "duplicate_name"


def test_unregister():
    reg = ToolRegistry()
    reg.register(_echo())
    assert reg.unregister("echo") is True
    assert not reg.contains("echo")
    assert reg.unregister("echo") is False


def test_deterministic_order():
    reg = ToolRegistry()
    reg.register(ToolSpec.create("calculator", risk_class="read"))
    reg.register(ToolSpec.create("echo", risk_class="read"))
    reg.register(ToolSpec.create("structured_data_lookup", risk_class="read"))
    assert reg.names() == ["calculator", "echo", "structured_data_lookup"]


def test_openai_tools_conversion():
    reg = ToolRegistry()
    reg.register(_echo())
    tools = reg.to_openai_tools()
    assert tools[0]["type"] == "function"
    assert tools[0]["function"]["name"] == "echo"
    assert tools[0]["function"]["parameters"]["type"] == "object"


def test_immutable_spec():
    s = _echo()
    with pytest.raises(Exception):
        s.name = "other"  # type: ignore[misc]


def test_registry_isolation():
    a = ToolRegistry()
    b = ToolRegistry()
    a.register(_echo())
    assert not b.contains("echo")


def test_plugin_metadata():
    s = ToolSpec.create(
        "echo",
        plugin_id="stdlib.echo",
        metadata={"version": "1"},
        risk_class="read",
    )
    assert s.plugin_id == "stdlib.echo"
    assert s.metadata["version"] == "1"


def test_multiple_tools_openai():
    reg = ToolRegistry()
    reg.register(ToolSpec.create("echo", risk_class="read"))
    reg.register(
        ToolSpec.create(
            "calculator",
            parameters={
                "type": "object",
                "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            },
            risk_class="read",
        )
    )
    assert len(reg.to_openai_tools()) == 2
