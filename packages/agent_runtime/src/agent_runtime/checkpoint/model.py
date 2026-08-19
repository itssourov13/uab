"""Versioned checkpoint model (Phase 4.11)."""

from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

CHECKPOINT_SCHEMA_VERSION = 1


@dataclass
class ToolCallLedgerEntry:
    """Tracks tool-call lifecycle for idempotency after crash."""

    tool_call_id: str
    tool_name: str
    status: str  # planned | started | completed | failed | unknown_after_crash
    arguments_digest: str = ""
    result_status: Optional[str] = None


@dataclass
class Checkpoint:
    task_id: str
    session_id: Optional[str] = None
    checkpoint_id: str = field(default_factory=lambda: f"ckpt_{uuid.uuid4().hex[:12]}")
    task_status: str = "running"
    loop_state: str = "IDLE"
    iteration_count: int = 0
    tool_call_count: int = 0
    budgets: dict[str, Any] = field(default_factory=dict)
    wall_time_s: float = 0.0
    cancel_requested: bool = False
    policy_profile_id: Optional[str] = None
    history: list[dict[str, Any]] = field(default_factory=list)
    memory_ids: list[str] = field(default_factory=list)
    tool_ledger: list[dict[str, Any]] = field(default_factory=list)
    pending_approvals: list[dict[str, Any]] = field(default_factory=list)
    recovery_required: bool = False
    timestamp: float = field(default_factory=time.time)
    schema_version: int = CHECKPOINT_SCHEMA_VERSION
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Checkpoint":
        if not isinstance(data, dict):
            raise ValueError("checkpoint must be an object")
        ver = int(data.get("schema_version") or 0)
        if ver != CHECKPOINT_SCHEMA_VERSION:
            raise ValueError(f"unsupported checkpoint schema_version: {ver}")
        if not data.get("task_id"):
            raise ValueError("checkpoint missing task_id")
        # Only allow plain JSON-compatible fields (no arbitrary objects)
        return cls(
            checkpoint_id=str(data.get("checkpoint_id") or f"ckpt_{uuid.uuid4().hex[:12]}"),
            task_id=str(data["task_id"]),
            session_id=data.get("session_id"),
            task_status=str(data.get("task_status") or "running"),
            loop_state=str(data.get("loop_state") or "IDLE"),
            iteration_count=int(data.get("iteration_count") or 0),
            tool_call_count=int(data.get("tool_call_count") or 0),
            budgets=dict(data.get("budgets") or {}),
            wall_time_s=float(data.get("wall_time_s") or 0.0),
            cancel_requested=bool(data.get("cancel_requested", False)),
            policy_profile_id=data.get("policy_profile_id"),
            history=list(data.get("history") or []),
            memory_ids=list(data.get("memory_ids") or []),
            tool_ledger=list(data.get("tool_ledger") or []),
            pending_approvals=list(data.get("pending_approvals") or []),
            recovery_required=bool(data.get("recovery_required", False)),
            timestamp=float(data.get("timestamp") or time.time()),
            schema_version=ver,
            metadata=dict(data.get("metadata") or {}),
        )
