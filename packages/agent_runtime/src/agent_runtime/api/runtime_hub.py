"""RuntimeHub — ephemeral control façade over durable TaskStore (Phase 5.1).

Authoritative state lives in TaskStore (SQLite by default in production).
Hub may hold live handles only; after process restart RAM is irrelevant.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Optional

from agent_runtime.brain.base import BrainBackend
from agent_runtime.checkpoint.store import CheckpointStore, InMemoryCheckpointStore
from agent_runtime.executor.executor import ToolExecutor
from agent_runtime.loop.states import LoopState
from agent_runtime.memory.provider import MemoryProvider
from agent_runtime.policy.engine import PolicyEngine
from agent_runtime.reports.builder import ReportBuilder
from agent_runtime.reports.models import Report
from agent_runtime.reports.render import JsonReportRenderer, MarkdownReportRenderer
from agent_runtime.reports.store import InMemoryReportStore, ReportStore
from agent_runtime.tasks.model import Task, TaskBudgets, TaskStatus
from agent_runtime.tasks.store import InMemoryTaskStore, TaskStore
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.worker import DurableWorker, WorkerConfig
from agent_runtime.audit.store import AuditStore, InMemoryAuditStore


@dataclass
class TaskRuntimeState:
    """Transient in-process handles only — not source of truth."""

    task_id: str
    loop_state: str = LoopState.IDLE.value
    run_task: Optional[asyncio.Task] = None
    last_result: Any = None
    report: Optional[Report] = None


@dataclass
class RuntimeHub:
    registry: ToolRegistry
    policy: PolicyEngine
    executor: ToolExecutor
    brain: BrainBackend
    task_store: TaskStore = field(default_factory=InMemoryTaskStore)
    checkpoint_store: CheckpointStore = field(default_factory=InMemoryCheckpointStore)
    report_store: ReportStore = field(default_factory=InMemoryReportStore)
    memory: MemoryProvider = field(default_factory=MemoryProvider)
    states: dict[str, TaskRuntimeState] = field(default_factory=dict)
    worker_config: WorkerConfig = field(default_factory=WorkerConfig)
    audit_store: AuditStore = field(default_factory=InMemoryAuditStore)

    def _worker(self) -> DurableWorker:
        return DurableWorker(
            store=self.task_store,
            registry=self.registry,
            policy=self.policy,
            executor=self.executor,
            brain=self.brain,
            checkpoint_store=self.checkpoint_store,
            memory=self.memory,
            config=self.worker_config,
        )

    def create_task(
        self,
        *,
        goal: str,
        scope: Optional[dict] = None,
        policy_profile: Optional[str] = None,
        model: Optional[str] = None,
        session_id: Optional[str] = None,
        budgets: Optional[TaskBudgets] = None,
        metadata: Optional[dict] = None,
    ) -> Task:
        task = Task(
            goal=goal,
            scope=dict(scope or {}),
            policy_profile=policy_profile,
            model=model,
            session_id=session_id,
            budgets=budgets or TaskBudgets(),
            metadata=dict(metadata or {}),
        )
        self.task_store.create(task)
        self.states[task.id] = TaskRuntimeState(task_id=task.id)
        return self.task_store.get(task.id)  # type: ignore

    def get_task(self, task_id: str) -> Optional[Task]:
        return self.task_store.get(task_id)

    def list_tasks(self) -> list[Task]:
        return self.task_store.list()

    async def start_task(self, task_id: str) -> Task:
        task = self.task_store.get(task_id)
        if task is None:
            raise KeyError(task_id)
        if task.status in (TaskStatus.SUCCEEDED, TaskStatus.CANCELLED, TaskStatus.TIMED_OUT):
            raise ValueError("invalid_state")
        st = self.states.setdefault(task_id, TaskRuntimeState(task_id=task_id))
        if st.run_task and not st.run_task.done():
            raise ValueError("invalid_state")

        worker = self._worker()

        async def _run():
            try:
                st.loop_state = "RUNNING"
                result = await worker.run_task(task_id)
                st.last_result = result
                st.loop_state = result.status
                t = self.task_store.get(task_id)
                if t is not None:
                    report = ReportBuilder().build(t, result)
                    st.report = report
                    self.report_store.save(report)
            except Exception as exc:
                st.loop_state = LoopState.FAILED.value
                st.last_result = {"error": str(exc)[:300]}

        st.run_task = asyncio.create_task(_run())
        return self.task_store.get(task_id) or task

    def pause_task(self, task_id: str) -> Task:
        task = self.task_store.get(task_id)
        if task is None:
            raise KeyError(task_id)
        try:
            self.task_store.transition(task_id, TaskStatus.PAUSED)
        except Exception:
            task.status = TaskStatus.PAUSED
            self.task_store.update(task)
        st = self.states.setdefault(task_id, TaskRuntimeState(task_id=task_id))
        st.loop_state = LoopState.PAUSED.value
        return self.task_store.get(task_id)  # type: ignore

    def cancel_task(self, task_id: str) -> Task:
        self.task_store.request_cancel(task_id)
        st = self.states.setdefault(task_id, TaskRuntimeState(task_id=task_id))
        st.loop_state = LoopState.CANCELLED.value
        return self.task_store.get(task_id)  # type: ignore

    async def resume_task(self, task_id: str) -> Task:
        task = self.task_store.get(task_id)
        if task is None:
            raise KeyError(task_id)
        if task.cancel_requested or task.status == TaskStatus.CANCELLED:
            raise ValueError("task_not_resumable")
        if task.status == TaskStatus.RECOVERY_REQUIRED:
            # Explicit resume from recovery: operator moves to RECOVERING then run
            try:
                self.task_store.transition(task_id, TaskStatus.RECOVERING)
            except Exception:
                pass
        return await self.start_task(task_id)

    def list_approvals(self, task_id: str) -> list[dict]:
        # Approvals remain loop-local in Phase 5.1; empty after restart until loop holds them
        return []

    def resolve_approval(self, task_id: str, approval_id: str, decision: str) -> bool:
        return False

    def get_report(self, task_id: str, fmt: str = "json") -> Optional[str]:
        st = self.states.get(task_id)
        report = st.report if st else None
        if report is None:
            reports = self.report_store.list(task_id)
            report = reports[0] if reports else None
        if report is None:
            return None
        if fmt == "markdown":
            return MarkdownReportRenderer().render(report)
        return JsonReportRenderer().render(report)
