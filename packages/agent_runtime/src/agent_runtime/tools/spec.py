"""ToolSpec — declaration only (Phase 4.6). No execution."""

from __future__ import annotations

import copy
import enum
import re
from dataclasses import dataclass, field
from typing import Any, Optional


class RiskClass(str, enum.Enum):
    READ = "read"
    WRITE = "write"
    NETWORK = "network"
    EXEC = "exec"
    BROWSER = "browser"
    DESTRUCTIVE = "destructive"


# Explicit permission tokens (not inferred from description)
ALLOWED_PERMISSIONS = frozenset(
    {
        "fs:read",
        "fs:write",
        "network:out",
        "network:in",
        "process:exec",
        "browser:control",
        "report:write",
    }
)

_TOOL_NAME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]{0,63}$")


class ToolRegistrationError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def validate_tool_name(name: str) -> str:
    if not isinstance(name, str) or not name.strip():
        raise ToolRegistrationError("invalid_name", "Tool name is required")
    name = name.strip()
    if not _TOOL_NAME_RE.match(name):
        raise ToolRegistrationError(
            "invalid_name",
            f"Invalid tool name {name!r}: must match [a-zA-Z][a-zA-Z0-9_]{{0,63}}",
        )
    return name


def validate_json_schema(parameters: Any) -> dict[str, Any]:
    if parameters is None:
        return {"type": "object", "properties": {}}
    if not isinstance(parameters, dict):
        raise ToolRegistrationError(
            "invalid_schema", "parameters must be a JSON Schema object (dict)"
        )
    schema = copy.deepcopy(parameters)
    t = schema.get("type", "object")
    if t != "object":
        raise ToolRegistrationError(
            "invalid_schema",
            f"Tool parameters.type must be 'object', got {t!r}",
        )
    if "properties" in schema and not isinstance(schema["properties"], dict):
        raise ToolRegistrationError(
            "invalid_schema", "parameters.properties must be an object"
        )
    if "properties" not in schema:
        schema["properties"] = {}
    if "required" in schema and not isinstance(schema["required"], list):
        raise ToolRegistrationError(
            "invalid_schema", "parameters.required must be a list"
        )
    return schema


def validate_permissions(permissions: Any) -> tuple[str, ...]:
    if permissions is None:
        return ()
    if not isinstance(permissions, (list, tuple, set)):
        raise ToolRegistrationError(
            "invalid_permissions", "permissions must be a list of strings"
        )
    out: list[str] = []
    for p in permissions:
        if not isinstance(p, str) or not p.strip():
            raise ToolRegistrationError(
                "invalid_permissions", f"Invalid permission entry: {p!r}"
            )
        p = p.strip()
        if p not in ALLOWED_PERMISSIONS:
            raise ToolRegistrationError(
                "invalid_permissions",
                f"Unknown permission {p!r}. Explicit allow-list only; "
                "permissions are not inferred from description.",
            )
        if p not in out:
            out.append(p)
    return tuple(out)


def parse_risk_class(value: Any) -> RiskClass:
    if isinstance(value, RiskClass):
        return value
    if not isinstance(value, str):
        raise ToolRegistrationError("invalid_risk_class", "risk_class is required")
    try:
        return RiskClass(value.strip().lower())
    except ValueError as exc:
        raise ToolRegistrationError(
            "invalid_risk_class",
            f"Unknown risk_class {value!r}; expected one of "
            f"{[r.value for r in RiskClass]}",
        ) from exc


@dataclass(frozen=True)
class ToolSpec:
    """Immutable tool declaration. Execution is out of scope for Phase 4.6."""

    name: str
    description: str = ""
    parameters: dict[str, Any] = field(default_factory=lambda: {"type": "object", "properties": {}})
    risk_class: RiskClass = RiskClass.READ
    permissions: tuple[str, ...] = ()
    default_timeout_s: float = 60.0
    max_concurrency: int = 1
    plugin_id: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        name: str,
        *,
        description: str = "",
        parameters: Optional[dict[str, Any]] = None,
        risk_class: Any = RiskClass.READ,
        permissions: Optional[list[str]] = None,
        default_timeout_s: float = 60.0,
        max_concurrency: int = 1,
        plugin_id: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> "ToolSpec":
        name = validate_tool_name(name)
        schema = validate_json_schema(parameters)
        perms = validate_permissions(permissions)
        rc = parse_risk_class(risk_class)
        if default_timeout_s <= 0:
            raise ToolRegistrationError(
                "invalid_timeout", "default_timeout_s must be positive"
            )
        if max_concurrency < 1:
            raise ToolRegistrationError(
                "invalid_concurrency", "max_concurrency must be >= 1"
            )
        return cls(
            name=name,
            description=description or "",
            parameters=schema,
            risk_class=rc,
            permissions=perms,
            default_timeout_s=float(default_timeout_s),
            max_concurrency=int(max_concurrency),
            plugin_id=plugin_id,
            metadata=copy.deepcopy(metadata or {}),
        )

    def to_openai_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": copy.deepcopy(self.parameters),
            },
        }
