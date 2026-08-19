"""Durable single-node worker (Phase 5.1)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Optional

from agent_runtime.brain.base import BrainBackend
from agent_runtime.checkpoint.service import CheckpointService
from agent_runtime.checkpoint.store import CheckpointStore, InMemoryCheckpointStore
from agent_runtime.executor.executor import ToolExecutor
from agent_runtime.loop.agent_loop import AutonomousLoop, LoopConfig
from agent_runtime.loop.result import TaskRunResult
from agent_runtime.memory.provider import MemoryProvider
from agent_runtime.policy.engine import PolicyEngine
from agent_runtime.tasks.ledger import LedgerStatus
from agent_runtime.tasks.model import TERMINAL_TASK_STATUSES, Task, TaskStatus
from agent_runtime.tasks.store import TaskStore
from agent_runtime.tools.registry import ToolRegistry


@dataclass
class WorkerConfig:
    worker_id: str = ""
    lease_seconds: float = 60.0
    auto_resume_recovery: bool = False  # if False, RECOVERY_REQUIRED stays until explicit

    def __post_init__(self) -> None:
        if not self.worker_id:
            self.worker_id = f"worker_{uuid.uuid4().hex[:8]}"


class DurableWorker:
    """Claims tasks from durable store and runs AutonomousLoop."""

    def __init__(
        self,
        *,
        store: TaskStore,
        registry: ToolRegistry,
        policy: PolicyEngine,
        executor: ToolExecutor,
        brain: BrainBackend,
        checkpoint_store: Optional[CheckpointStore] = None,
        memory: Optional[MemoryProvider] = None,
        config: Optional[WorkerConfig] = None,
        loop_config: Optional[LoopConfig] = None,
    ):
        self.store = store
        self.registry = registry
        self.policy = policy
        self.executor = executor
        self.brain = brain
        self.checkpoint_store = checkpoint_store or InMemoryCheckpointStore()
        self.memory = memory or MemoryProvider()
        self.config = config or WorkerConfig()
        self.loop_config = loop_config or LoopConfig()
        self.checkpoint_service = CheckpointService(self.checkpoint_store, store)

    def recover_stale(self) -> list[Task]:
        return self.store.recover_stale_leases()

    def discover_runnable(self) -> list[Task]:
        self.recover_stale()
        out = []
        for t in self.store.list():
            if t.cancel_requested or t.status in TERMINAL_TASK_STATUSES:
                continue
            if t.status == TaskStatus.RECOVERY_REQUIRED and not self.config.auto_resume_recovery:
                continue
            if t.status in (
                TaskStatus.CREATED,
                TaskStatus.RUNNING,
                TaskStatus.PAUSED,
                TaskStatus.RECOVERING,
            ):
                out.append(t)
            elif t.status == TaskStatus.RECOVERY_REQUIRED and self.config.auto_resume_recovery:
                out.append(t)
        return out

    def claim(self, task_id: str) -> Task:
        return self.store.claim(task_id, self.config.worker_id, self.config.lease_seconds)

    def _build_loop(self) -> AutonomousLoop:
        return AutonomousLoop(
            brain=self.brain,
            registry=self.registry,
            executor=self.executor,
            store=self.store,
            config=self.loop_config,
            memory=self.memory,
            checkpoint_store=self.checkpoint_store,
        )

    async def run_task(self, task_id: str) -> TaskRunResult:
        task = self.store.get(task_id)
        if task is None:
            raise KeyError(task_id)
        if task.cancel_requested or task.status == TaskStatus.CANCELLED:
            raise RuntimeError("cancelled tasks cannot run")

        # Uncertain tools after crash: never auto-replay
        uncertain = [
            e
            for e in self.store.ledger_list(task_id)
            if e.status == LedgerStatus.UNKNOWN_AFTER_CRASH
        ]
        if uncertain and task.status != TaskStatus.RECOVERING:
            task.status = TaskStatus.RECOVERY_REQUIRED
            task.recovery_reason = "unknown_tool_after_crash"
            self.store.update(task)
            return TaskRunResult(
                task_id=task_id,
                status=TaskStatus.RECOVERY_REQUIRED.value,
                stop_reason="unknown_after_crash",
                error="uncertain tool execution requires explicit recovery",
                iterations=task.iteration_count,
                tool_calls=task.tool_call_count,
            )

        claimed = self.claim(task_id)
        loop = self._build_loop()

        # Resume from checkpoint if present
        if claimed.checkpoint_ref and claimed.status in (
            TaskStatus.RUNNING,
            TaskStatus.PAUSED,
            TaskStatus.RECOVERING,
            TaskStatus.RECOVERY_REQUIRED,
        ):
            try:
                if claimed.status == TaskStatus.RECOVERY_REQUIRED and self.config.auto_resume_recovery:
                    self.store.transition(task_id, TaskStatus.RECOVERING)
                loop._task = self.store.get(task_id)
                cp = self.checkpoint_store.load(task_id)
                if cp is not None:
                    loop.resume_from_checkpoint(cp)
            except Exception as exc:
                # Keep recovery visible
                t = self.store.get(task_id)
                if t and t.status not in TERMINAL_TASK_STATUSES:
                    t.status = TaskStatus.RECOVERY_REQUIRED
                    t.recovery_reason = f"resume_failed:{exc}"[:200]
                    self.store.update(t)
                raise

        if claimed.status == TaskStatus.CREATED:
            try:
                self.store.transition(task_id, TaskStatus.RUNNING)
            except Exception:
                pass
        elif claimed.status == TaskStatus.RECOVERING:
            try:
                self.store.transition(task_id, TaskStatus.RUNNING)
            except Exception:
                pass

        task = self.store.get(task_id)
        assert task is not None
        try:
            result = await loop.run(task)
            self.store.renew_lease(task_id, self.config.worker_id, self.config.lease_seconds)
            return result
        finally:
            try:
                self.store.release_lease(task_id, self.config.worker_id)
            except Exception:
                pass

    async def run_once(self) -> Optional[TaskRunResult]:
        """Claim and run one runnable task if any."""
        for task in self.discover_runnable():
            try:
                return await self.run_task(task.id)
            except ValueError as e:
                if "claimed" in str(e):
                    continue
                raise
        return None
