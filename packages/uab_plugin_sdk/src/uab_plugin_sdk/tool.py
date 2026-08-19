"""Tool declarations compatible with runtime ToolSpec semantics."""

from __future__ import annotations

import enum
from dataclasses import asdict, dataclass, field
from typing import Any, Optional


class RiskClass(str, enum.Enum):
    READ = "read"
    WRITE = "write"
    NETWORK = "network"
    EXEC = "exec"
    BROWSER = "browser"
    DESTRUCTIVE = "destructive"


VALID_PERMISSIONS = frozenset(
    {
        "fs:read",
        "fs:write",
        "network:out",
        "process:exec",
        "browser",
    }
)


@dataclass
class ToolDeclaration:
    """SDK-side tool declaration. Runtime adapts this to ToolSpec."""

    name: str
    description: str = ""
    parameters: dict[str, Any] = field(default_factory=lambda: {"type": "object", "properties": {}})
    risk_class: RiskClass = RiskClass.READ
    permissions: list[str] = field(default_factory=list)
    default_timeout_s: float = 60.0
    max_concurrency: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["risk_class"] = self.risk_class.value
        return d

    @classmethod
    def create(
        cls,
        name: str,
        *,
        description: str = "",
        parameters: Optional[dict[str, Any]] = None,
        risk_class: RiskClass | str = RiskClass.READ,
        permissions: Optional[list[str]] = None,
        default_timeout_s: float = 60.0,
        max_concurrency: int = 1,
        metadata: Optional[dict[str, Any]] = None,
    ) -> "ToolDeclaration":
        rc = risk_class if isinstance(risk_class, RiskClass) else RiskClass(str(risk_class))
        return cls(
            name=name,
            description=description,
            parameters=parameters or {"type": "object", "properties": {}},
            risk_class=rc,
            permissions=list(permissions or []),
            default_timeout_s=float(default_timeout_s),
            max_concurrency=max(1, int(max_concurrency)),
            metadata=dict(metadata or {}),
        )
