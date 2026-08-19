"""Append-only task audit events (Phase 5.2)."""

from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

from agent_runtime.memory.redact import redact_value


@dataclass
class AuditEvent:
    task_id: str
    type: str
    sequence: int = 0
    id: str = field(default_factory=lambda: f"evt_{uuid.uuid4().hex[:12]}")
    timestamp: float = field(default_factory=time.time)
    severity: str = "info"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "sequence": self.sequence,
            "timestamp": self.timestamp,
            "type": self.type,
            "severity": self.severity,
            "metadata": redact_value(dict(self.metadata)),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AuditEvent":
        return cls(
            id=str(data.get("id") or f"evt_{uuid.uuid4().hex[:12]}"),
            task_id=str(data["task_id"]),
            sequence=int(data.get("sequence") or 0),
            timestamp=float(data.get("timestamp") or time.time()),
            type=str(data.get("type") or "unknown"),
            severity=str(data.get("severity") or "info"),
            metadata=dict(data.get("metadata") or {}),
        )
