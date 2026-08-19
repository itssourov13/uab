"""Checkpoint create/restore helpers for AutonomousLoop (Phase 4.11)."""

from __future__ import annotations

from typing import Any, Optional

from agent_runtime.checkpoint.model import Checkpoint
from agent_runtime.checkpoint.store import CheckpointStore
from agent_runtime.tasks.model import Task, TaskBudgets, TaskStatus
from agent_runtime.tasks.store import TaskStore


class CheckpointService:
    def __init__(self, store: CheckpointStore, task_store: TaskStore):
        self.store = store
        self.task_store = task_store

    def create_from_task(
        self,
        task: Task,
        *,
        loop_state: str,
        history: list[dict[str, Any]],
        wall_time_s: float = 0.0,
        memory_ids: Optional[list[str]] = None,
        tool_ledger: Optional[list[dict[str, Any]]] = None,
        pending_approvals: Optional[list[dict[str, Any]]] = None,
        recovery_required: bool = False,
        metadata: Optional[dict[str, Any]] = None,
    ) -> Checkpoint:
        cp = Checkpoint(
            task_id=task.id,
            session_id=task.session_id,
            task_status=task.status.value if hasattr(task.status, "value") else str(task.status),
            loop_state=loop_state,
            iteration_count=task.iteration_count,
            tool_call_count=task.tool_call_count,
            budgets={
                "max_iterations": task.budgets.max_iterations,
                "max_wall_time_s": task.budgets.max_wall_time_s,
                "max_tool_calls": task.budgets.max_tool_calls,
            },
            wall_time_s=wall_time_s,
            cancel_requested=task.cancel_requested,
            policy_profile_id=task.policy_profile,
            history=list(history),
            memory_ids=list(memory_ids or []),
            tool_ledger=list(tool_ledger or []),
            pending_approvals=list(pending_approvals or []),
            recovery_required=recovery_required,
            metadata=dict(metadata or {}),
        )
        self.store.save(cp)
        task.checkpoint_ref = cp.checkpoint_id
        try:
            self.task_store.update(task)
        except Exception:
            pass
        try:
            if hasattr(self.task_store, "set_checkpoint_meta"):
                self.task_store.set_checkpoint_meta(task.id, cp.checkpoint_id, "")
        except Exception:
            pass
        return cp

    def load_latest(self, task_id: str) -> Optional[Checkpoint]:
        return self.store.load(task_id)

    def apply_to_task(self, cp: Checkpoint, task: Task) -> Task:
        """Restore counters/flags onto task object (policy re-eval happens at execute time)."""
        if cp.cancel_requested:
            task.cancel_requested = True
        task.iteration_count = cp.iteration_count
        task.tool_call_count = cp.tool_call_count
        if cp.budgets:
            task.budgets = TaskBudgets(
                max_iterations=int(cp.budgets.get("max_iterations") or task.budgets.max_iterations),
                max_wall_time_s=cp.budgets.get("max_wall_time_s"),
                max_tool_calls=cp.budgets.get("max_tool_calls"),
            )
        task.checkpoint_ref = cp.checkpoint_id
        if cp.session_id:
            task.session_id = cp.session_id
        return task

    def discover_recoverable(self) -> list[Checkpoint]:
        out = []
        for tid in self.store.list_task_ids():
            cp = self.store.load(tid)
            if cp is None:
                continue
            if cp.cancel_requested or cp.task_status in ("cancelled", "succeeded", "failed"):
                continue
            if cp.task_status in ("running", "paused") or cp.recovery_required:
                out.append(cp)
        return out
