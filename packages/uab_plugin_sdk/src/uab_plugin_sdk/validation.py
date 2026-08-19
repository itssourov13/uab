"""Deterministic validation — no silent repair."""

from __future__ import annotations

import re
from typing import Iterable

from uab_plugin_sdk.errors import ValidationError
from uab_plugin_sdk.manifest import IsolationMode, PluginManifest
from uab_plugin_sdk.tool import VALID_PERMISSIONS, RiskClass, ToolDeclaration

_PLUGIN_ID_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+([.-][a-zA-Z0-9]+)*$")
_TOOL_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def validate_manifest(manifest: PluginManifest) -> None:
    if not manifest.plugin_id or not _PLUGIN_ID_RE.match(manifest.plugin_id):
        raise ValidationError(
            f"invalid plugin_id: {manifest.plugin_id!r} (expected dotted lowercase id)"
        )
    if not manifest.version or not _VERSION_RE.match(manifest.version):
        raise ValidationError(f"invalid version: {manifest.version!r}")
    if not manifest.min_sdk_version or not _VERSION_RE.match(manifest.min_sdk_version):
        raise ValidationError(f"invalid min_sdk_version: {manifest.min_sdk_version!r}")
    if not manifest.min_runtime_version or not _VERSION_RE.match(manifest.min_runtime_version):
        raise ValidationError(f"invalid min_runtime_version: {manifest.min_runtime_version!r}")
    if manifest.max_runtime_version is not None and not _VERSION_RE.match(
        manifest.max_runtime_version
    ):
        raise ValidationError(f"invalid max_runtime_version: {manifest.max_runtime_version!r}")
    if not isinstance(manifest.isolation_default, IsolationMode):
        raise ValidationError("isolation_default must be IsolationMode")
    if manifest.config_schema is not None and not isinstance(manifest.config_schema, dict):
        raise ValidationError("config_schema must be a dict or None")
    # secrets must never appear in metadata keys commonly used for credentials
    for key in ("secret", "password", "token", "api_key", "credential"):
        if key in (manifest.metadata or {}):
            raise ValidationError(f"manifest.metadata must not contain secret field {key!r}")


def validate_tool(tool: ToolDeclaration) -> None:
    if not tool.name or not _TOOL_NAME_RE.match(tool.name):
        raise ValidationError(f"invalid tool name: {tool.name!r}")
    if not isinstance(tool.risk_class, RiskClass):
        raise ValidationError(f"invalid risk_class: {tool.risk_class!r}")
    for perm in tool.permissions:
        if perm not in VALID_PERMISSIONS:
            raise ValidationError(f"invalid permission: {perm!r}")
    if not isinstance(tool.parameters, dict):
        raise ValidationError("parameters must be a dict (JSON Schema object)")
    if tool.parameters and tool.parameters.get("type") not in (None, "object"):
        raise ValidationError("parameters.type must be 'object' when present")
    if tool.default_timeout_s <= 0:
        raise ValidationError("default_timeout_s must be positive")
    if tool.max_concurrency < 1:
        raise ValidationError("max_concurrency must be >= 1")


def validate_tools(tools: Iterable[ToolDeclaration]) -> list[ToolDeclaration]:
    seen: set[str] = set()
    out: list[ToolDeclaration] = []
    for tool in tools:
        validate_tool(tool)
        if tool.name in seen:
            raise ValidationError(f"duplicate tool name: {tool.name}")
        seen.add(tool.name)
        out.append(tool)
    return out
