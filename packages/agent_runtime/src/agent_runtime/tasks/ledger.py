"""Durable tool execution ledger (Phase 5.1)."""

from __future__ import annotations

import enum
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Optional


class LedgerStatus(str, enum.Enum):
    PLANNED = "planned"
    STARTED = "started"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    UNKNOWN_AFTER_CRASH = "unknown_after_crash"


@dataclass
class LedgerEntry:
    task_id: str
    tool_call_id: str
    tool_name: str
    status: LedgerStatus = LedgerStatus.PLANNED
    id: str = field(default_factory=lambda: f"led_{uuid.uuid4().hex[:12]}")
    arguments_digest: str = ""
    result_status: Optional[str] = None
    error_code: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    metadata: dict[str, Any] = field(default_factory=dict)

    def touch(self) -> None:
        self.updated_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LedgerEntry":
        st = data.get("status", "planned")
        status = st if isinstance(st, LedgerStatus) else LedgerStatus(str(st))
        return cls(
            id=str(data.get("id") or f"led_{uuid.uuid4().hex[:12]}"),
            task_id=str(data["task_id"]),
            tool_call_id=str(data["tool_call_id"]),
            tool_name=str(data.get("tool_name") or ""),
            status=status,
            arguments_digest=str(data.get("arguments_digest") or ""),
            result_status=data.get("result_status"),
            error_code=data.get("error_code"),
            created_at=float(data.get("created_at") or time.time()),
            updated_at=float(data.get("updated_at") or time.time()),
            metadata=dict(data.get("metadata") or {}),
        )
