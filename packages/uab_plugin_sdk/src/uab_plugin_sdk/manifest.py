"""PluginManifest — package-level metadata (no secrets, no authorization)."""

from __future__ import annotations

import enum
from dataclasses import asdict, dataclass, field
from typing import Any, Optional


class IsolationMode(str, enum.Enum):
    IN_PROCESS = "in_process"
    SUBPROCESS = "subprocess"
    CONTAINER = "container"
    REMOTE = "remote"


@dataclass
class PluginManifest:
    plugin_id: str
    version: str
    name: str = ""
    description: str = ""
    min_sdk_version: str = "0.1.0"
    min_runtime_version: str = "0.1.0"
    max_runtime_version: Optional[str] = None
    isolation_default: IsolationMode = IsolationMode.IN_PROCESS
    provides: list[str] = field(default_factory=list)
    config_schema: Optional[dict[str, Any]] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["isolation_default"] = self.isolation_default.value
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PluginManifest":
        iso = data.get("isolation_default", IsolationMode.IN_PROCESS)
        if isinstance(iso, str):
            iso = IsolationMode(iso)
        return cls(
            plugin_id=str(data["plugin_id"]),
            version=str(data["version"]),
            name=str(data.get("name") or data.get("plugin_id") or ""),
            description=str(data.get("description") or ""),
            min_sdk_version=str(data.get("min_sdk_version") or "0.1.0"),
            min_runtime_version=str(data.get("min_runtime_version") or "0.1.0"),
            max_runtime_version=data.get("max_runtime_version"),
            isolation_default=iso,
            provides=list(data.get("provides") or []),
            config_schema=data.get("config_schema"),
            metadata=dict(data.get("metadata") or {}),
        )
