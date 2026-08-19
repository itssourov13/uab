"""Task model and status state machine (Phase 4.5 + 5.1 durable fields)."""

from __future__ import annotations

import enum
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_id() -> str:
    return f"task_{uuid.uuid4().hex[:12]}"


class TaskStatus(str, enum.Enum):
    CREATED = "created"
    RUNNING = "running"
    PAUSED = "paused"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"
    RECOVERY_REQUIRED = "recovery_required"
    RECOVERING = "recovering"


VALID_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.CREATED: {TaskStatus.RUNNING, TaskStatus.CANCELLED},
    TaskStatus.RUNNING: {
        TaskStatus.PAUSED,
        TaskStatus.SUCCEEDED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
        TaskStatus.TIMED_OUT,
        TaskStatus.RECOVERY_REQUIRED,
    },
    TaskStatus.PAUSED: {TaskStatus.RUNNING, TaskStatus.CANCELLED, TaskStatus.RECOVERY_REQUIRED},
    TaskStatus.RECOVERY_REQUIRED: {
        TaskStatus.RECOVERING,
        TaskStatus.CANCELLED,
        TaskStatus.FAILED,
    },
    TaskStatus.RECOVERING: {
        TaskStatus.RUNNING,
        TaskStatus.PAUSED,
        TaskStatus.SUCCEEDED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
        TaskStatus.TIMED_OUT,
        TaskStatus.RECOVERY_REQUIRED,
    },
    TaskStatus.SUCCEEDED: set(),
    TaskStatus.FAILED: set(),
    TaskStatus.CANCELLED: set(),
    TaskStatus.TIMED_OUT: set(),
}

TERMINAL_TASK_STATUSES = frozenset(
    {
        TaskStatus.SUCCEEDED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
        TaskStatus.TIMED_OUT,
    }
)


class TaskTransitionError(Exception):
    def __init__(self, task_id: str, current: TaskStatus, target: TaskStatus):
        self.task_id = task_id
        self.current = current
        self.target = target
        super().__init__(
            f"Invalid transition for {task_id}: {current.value} → {target.value}"
        )


@dataclass
class TaskBudgets:
    max_iterations: int = 20
    max_wall_time_s: Optional[float] = None
    max_tool_calls: Optional[int] = None


@dataclass
class WorkerLease:
    worker_id: str
    claimed_at: datetime = field(default_factory=_utcnow)
    lease_until: datetime = field(default_factory=_utcnow)


@dataclass
class Task:
    goal: str
    id: str = field(default_factory=_new_id)
    status: TaskStatus = TaskStatus.CREATED
    session_id: Optional[str] = None
    model: Optional[str] = None
    created_at: datetime = field(default_factory=_utcnow)
    updated_at: datetime = field(default_factory=_utcnow)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    last_activity_at: Optional[datetime] = None
    scope: dict[str, Any] = field(default_factory=dict)
    policy_profile: Optional[str] = None
    budgets: TaskBudgets = field(default_factory=TaskBudgets)
    iteration_count: int = 0
    tool_call_count: int = 0
    cancel_requested: bool = False
    checkpoint_ref: Optional[str] = None
    report_ref: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    # Phase 5.1 durable worker fields
    worker_id: Optional[str] = None
    lease_until: Optional[datetime] = None
    recovery_reason: Optional[str] = None
    # Phase 7.1 platform context (optional for backward compat)
    org_id: Optional[str] = None
    project_id: Optional[str] = None
    config_snapshot: Optional[dict] = None  # Phase 7.3 pack/engagement freeze

    @property
    def task_id(self) -> str:
        return self.id

    def touch(self) -> None:
        now = _utcnow()
        self.updated_at = now
        self.last_activity_at = now

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        for key in (
            "created_at",
            "updated_at",
            "started_at",
            "completed_at",
            "last_activity_at",
            "lease_until",
        ):
            val = getattr(self, key)
            d[key] = val.isoformat() if isinstance(val, datetime) else None
        d["budgets"] = asdict(self.budgets)
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Task":
        budgets_raw = data.get("budgets") or {}
        budgets = TaskBudgets(
            max_iterations=int(budgets_raw.get("max_iterations", 20)),
            max_wall_time_s=budgets_raw.get("max_wall_time_s"),
            max_tool_calls=budgets_raw.get("max_tool_calls"),
        )
        status = data.get("status", "created")
        st = status if isinstance(status, TaskStatus) else TaskStatus(str(status))

        def _dt(v: Any) -> Optional[datetime]:
            if v is None:
                return None
            if isinstance(v, datetime):
                return v
            return datetime.fromisoformat(str(v))

        return cls(
            goal=data["goal"],
            id=data.get("id") or data.get("task_id") or _new_id(),
            status=st,
            session_id=data.get("session_id"),
            model=data.get("model"),
            created_at=_dt(data.get("created_at")) or _utcnow(),
            updated_at=_dt(data.get("updated_at")) or _utcnow(),
            started_at=_dt(data.get("started_at")),
            completed_at=_dt(data.get("completed_at")),
            last_activity_at=_dt(data.get("last_activity_at")),
            scope=dict(data.get("scope") or {}),
            policy_profile=data.get("policy_profile"),
            budgets=budgets,
            iteration_count=int(data.get("iteration_count") or 0),
            tool_call_count=int(data.get("tool_call_count") or 0),
            cancel_requested=bool(data.get("cancel_requested", False)),
            checkpoint_ref=data.get("checkpoint_ref"),
            report_ref=data.get("report_ref"),
            error_code=data.get("error_code"),
            error_message=data.get("error_message"),
            metadata=dict(data.get("metadata") or {}),
            worker_id=data.get("worker_id"),
            lease_until=_dt(data.get("lease_until")),
            recovery_reason=data.get("recovery_reason"),
            org_id=data.get("org_id"),
            project_id=data.get("project_id"),
            config_snapshot=data.get("config_snapshot"),
        )


def assert_transition_allowed(task: Task, target: TaskStatus) -> None:
    allowed = VALID_TRANSITIONS.get(task.status, set())
    if target not in allowed:
        raise TaskTransitionError(task.id, task.status, target)
