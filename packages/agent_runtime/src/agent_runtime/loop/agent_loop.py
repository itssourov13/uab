"""Autonomous agent loop — state machine orchestration (Phase 4.9).

Orchestrates Brain → Policy → Executor. Does not implement tools itself.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from agent_runtime.checkpoint.model import Checkpoint
    from agent_runtime.checkpoint.store import CheckpointStore

from agent_runtime.brain.base import AssistantTurn, BrainBackend, BrainError
from agent_runtime.executor.executor import ToolExecutor
from agent_runtime.executor.result import ToolResult, ToolResultStatus
from agent_runtime.loop.events import EventSink, LoopEvent, null_sink
from agent_runtime.loop.history import ConversationHistory
from agent_runtime.loop.result import TaskRunResult
from agent_runtime.loop.states import TERMINAL_STATES, LoopState
from agent_runtime.policy.engine import TaskPolicyContext
from agent_runtime.tasks.model import Task, TaskStatus
from agent_runtime.tasks.store import TaskStore
from agent_runtime.tasks.ledger import LedgerEntry, LedgerStatus
from agent_runtime.concurrency import ConcurrencyLimits, ConcurrencyScheduler
from agent_runtime.audit.store import AuditStore, InMemoryAuditStore
from datetime import datetime, timezone
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.memory import ContextBuilder, MemoryProvider, MemoryRecord, MemoryLayer, MemoryDurability


@dataclass
class PendingApproval:
    tool_call_id: str
    tool_name: str
    arguments: dict[str, Any]
    policy_id: Optional[str]
    reason: str
    timestamp: float = field(default_factory=time.time)


@dataclass
class LoopConfig:
    max_provider_retries: int = 2
    system_prompt: str = (
        "You are an autonomous agent. Use tools when needed. "
        "When the task is complete, respond with a clear final answer and no tool calls."
    )


class AutonomousLoop:
    """Deterministic iterative loop. One task per instance recommended."""

    def __init__(
        self,
        *,
        brain: BrainBackend,
        registry: ToolRegistry,
        executor: ToolExecutor,
        store: TaskStore,
        config: Optional[LoopConfig] = None,
        event_sink: Optional[EventSink] = None,
        memory: Optional["MemoryProvider"] = None,
        context_builder: Optional["ContextBuilder"] = None,
        checkpoint_store: Optional["CheckpointStore"] = None,
        audit_store: Optional["AuditStore"] = None,
        concurrency: Optional["ConcurrencyScheduler"] = None,
        concurrency_limits: Optional["ConcurrencyLimits"] = None,
    ):
        self.brain = brain
        self.registry = registry
        self.executor = executor
        self.store = store
        self.config = config or LoopConfig()
        self.event_sink = event_sink or null_sink
        self.memory = memory
        self.context_builder = context_builder or ContextBuilder()
        self.checkpoint_store = checkpoint_store
        self.checkpoint_service = None
        if checkpoint_store is not None:
            from agent_runtime.checkpoint.service import CheckpointService
            self.checkpoint_service = CheckpointService(checkpoint_store, store)
        self.tool_ledger: list[dict] = []
        self.audit = audit_store or InMemoryAuditStore()
        self.concurrency = concurrency or ConcurrencyScheduler(concurrency_limits)

        self.state = LoopState.IDLE
        self.history = ConversationHistory()
        self.pending_approvals: list[PendingApproval] = []
        self.timeline: list[dict[str, Any]] = []
        self._started_monotonic: float = 0.0
        self._task: Optional[Task] = None

    def _emit(self, name: str, **data: Any) -> None:
        tid = self._task.id if self._task else ""
        ev = LoopEvent(name=name, task_id=tid, data=data)
        self.timeline.append({"event": name, **data})
        try:
            self.event_sink(ev)
        except Exception:
            pass

    def _set_state(self, state: LoopState) -> None:
        self.state = state

    def _refresh_task(self) -> Task:
        assert self._task is not None
        t = self.store.get(self._task.id)
        if t is None:
            raise RuntimeError(f"Task disappeared: {self._task.id}")
        self._task = t
        return t

    def _budget_exceeded(self, task: Task) -> Optional[str]:
        b = task.budgets
        if task.iteration_count >= b.max_iterations:
            return "max_iterations"
        if b.max_tool_calls is not None and task.tool_call_count >= b.max_tool_calls:
            return "max_tool_calls"
        if b.max_wall_time_s is not None:
            # Prefer persisted wall-clock start for restart safety
            if task.started_at is not None:
                start = task.started_at
                if start.tzinfo is None:
                    start = start.replace(tzinfo=timezone.utc)
                elapsed = (datetime.now(timezone.utc) - start).total_seconds()
            else:
                elapsed = time.monotonic() - self._started_monotonic
            if elapsed >= b.max_wall_time_s:
                return "max_wall_time"
        return None

    def _policy_ctx(self, task: Task) -> TaskPolicyContext:
        return TaskPolicyContext(
            iteration_count=task.iteration_count,
            tool_call_count=task.tool_call_count,
            wall_time_s=time.monotonic() - self._started_monotonic,
        )

    def _checkpoint(self, label: str) -> None:
        task = self._refresh_task()
        prev = self.state
        self._set_state(LoopState.CHECKPOINTING)
        task.metadata = {
            **task.metadata,
            "loop_state": prev.value,
            "messages_len": len(self.history.messages),
            "last_checkpoint_label": label,
        }
        try:
            if self.checkpoint_service is not None:
                mem_ids = []
                if self.memory is not None:
                    mem_ids = [r.id for r in self.memory.list(task.id)]
                cp = self.checkpoint_service.create_from_task(
                    task,
                    loop_state=prev.value,
                    history=self.history.snapshot(),
                    wall_time_s=time.monotonic() - self._started_monotonic,
                    memory_ids=mem_ids,
                    tool_ledger=list(self.tool_ledger),
                    pending_approvals=[
                        {
                            "tool_call_id": p.tool_call_id,
                            "tool_name": p.tool_name,
                            "reason": p.reason,
                        }
                        for p in self.pending_approvals
                    ],
                    metadata={"label": label},
                )
                task.checkpoint_ref = cp.checkpoint_id
            else:
                task.checkpoint_ref = f"ckpt:{task.id}:{label}:{task.iteration_count}"
            self.store.update(task)
            self._emit("checkpoint_created", label=label, ref=task.checkpoint_ref)
        except Exception as exc:
            self._emit("checkpoint_failed", error=str(exc)[:200])
        self._task = task
        self._set_state(prev)

    async def run(self, task: Task) -> TaskRunResult:
        """Run until terminal state. Cooperative; checks cancel/budgets each iteration."""
        self._task = task
        self._started_monotonic = time.monotonic()
        self.history = ConversationHistory()
        self.pending_approvals = []
        self.timeline = []
        self._set_state(LoopState.VALIDATING)
        self._emit("task_started", goal=task.goal)

        # Ensure task is running in store
        if task.status == TaskStatus.CREATED:
            try:
                self.store.transition(task.id, TaskStatus.RUNNING)
            except Exception:
                if self.store.get(task.id) is None:
                    self.store.create(task)
                    self.store.transition(task.id, TaskStatus.RUNNING)
        task = self._refresh_task()

        if not self.history.messages:
            if self.config.system_prompt:
                self.history.add({"role": "system", "content": self.config.system_prompt})
            self.history.add({"role": "user", "content": task.goal})

        self._checkpoint("start")

        final_response: Optional[str] = None
        stop_reason = ""
        error: Optional[str] = None

        while self.state not in TERMINAL_STATES:
            task = self._refresh_task()

            if task.cancel_requested or task.status == TaskStatus.CANCELLED:
                self._set_state(LoopState.CANCELLED)
                stop_reason = "cancelled"
                try:
                    if task.status != TaskStatus.CANCELLED:
                        self.store.transition(task.id, TaskStatus.CANCELLED, cancel_requested=True)
                except Exception:
                    pass
                self._emit("task_cancelled")
                break

            budget_hit = self._budget_exceeded(task)
            if budget_hit:
                self._set_state(LoopState.TIMED_OUT)
                stop_reason = budget_hit
                try:
                    self.store.transition(
                        task.id,
                        TaskStatus.TIMED_OUT,
                        error_code=budget_hit,
                        error_message=f"Budget exhausted: {budget_hit}",
                    )
                except Exception:
                    pass
                self._emit("task_failed", reason=budget_hit)
                break

            if self.pending_approvals:
                self._set_state(LoopState.WAITING_APPROVAL)
                self._emit("approval_requested", count=len(self.pending_approvals))
                # Cooperative pause — caller may approve/deny then continue
                try:
                    self.store.transition(task.id, TaskStatus.PAUSED)
                except Exception:
                    pass
                self._set_state(LoopState.PAUSED)
                stop_reason = "waiting_approval"
                break

            # --- REASONING ---
            self._set_state(LoopState.REASONING)
            self._emit("reasoning_started", iteration=task.iteration_count)
            tools = self.registry.to_openai_tools() or None

            try:
                turn = await self._call_brain(tools)
            except BrainError as be:
                recovered = await self._handle_brain_error(be)
                if recovered is None:
                    self._set_state(LoopState.FAILED)
                    stop_reason = be.code
                    error = be.message
                    try:
                        self.store.transition(
                            task.id,
                            TaskStatus.FAILED,
                            error_code=be.code,
                            error_message=be.message[:500],
                        )
                    except Exception:
                        pass
                    self._emit("task_failed", reason=be.code)
                    break
                turn = recovered

            self._emit(
                "brain_response_received",
                finish_reason=turn.finish_reason,
                has_tools=turn.has_tool_calls,
            )

            task = self._refresh_task()
            task.iteration_count += 1
            self.store.update(task)

            if turn.has_tool_calls:
                self._emit("tool_call_detected", count=len(turn.tool_calls))
                # Record assistant message with tool_calls
                self.history.add(
                    {
                        "role": "assistant",
                        "content": turn.content,
                        "tool_calls": turn.tool_calls,
                    }
                )
                await self._dispatch_tools(turn.tool_calls)
                self._checkpoint("after_tools")
                self._set_state(LoopState.CONTINUING)
                continue

            # Final text response
            final_response = turn.content or ""
            self.history.add({"role": "assistant", "content": final_response})
            self._set_state(LoopState.FINALIZING)
            stop_reason = "final_response"
            try:
                self.store.transition(task.id, TaskStatus.SUCCEEDED)
            except Exception:
                pass
            self._checkpoint("final")
            self._set_state(LoopState.DONE)
            self._emit("task_completed")
            break

        task = self._refresh_task()
        return TaskRunResult(
            task_id=task.id,
            status=self.state.value,
            final_response=final_response,
            iterations=task.iteration_count,
            tool_calls=task.tool_call_count,
            stop_reason=stop_reason,
            timeline=list(self.timeline),
            error=error,
        )

    async def _call_brain(self, tools: Optional[list]) -> AssistantTurn:
        retries = 0
        last_err: Optional[BrainError] = None
        while retries <= self.config.max_provider_retries:
            try:
                msgs = self.history.snapshot()
                if self._task is not None:
                    built = self.context_builder.build(
                        self._task,
                        history_messages=msgs,
                        memory=self.memory,
                        system_prompt=None,  # already in history if set
                    )
                    if built.compacted:
                        self._emit("context_compacted", estimated_chars=built.estimated_chars)
                    msgs = built.messages
                return await self.brain.complete(
                    msgs,
                    tools=tools,
                    session_id=self._task.session_id if self._task else None,
                    model=self._task.model if self._task else None,
                )
            except BrainError as be:
                last_err = be
                if be.code in ("not_logged_in", "invalid_request", "security_denied"):
                    raise
                if be.retryable is True or be.code in (
                    "timeout",
                    "provider_unavailable",
                    "empty_response",
                    "stale_response",
                    "rate_limited",
                ):
                    retries += 1
                    self._emit("provider_retry", code=be.code, attempt=retries)
                    continue
                raise
        assert last_err is not None
        raise last_err

    async def _handle_brain_error(self, be: BrainError) -> Optional[AssistantTurn]:
        # Already exhausted retries inside _call_brain
        return None

    async def _dispatch_tools(self, tool_calls: list[dict[str, Any]]) -> None:
        import asyncio
        import json
        from datetime import datetime, timezone

        self._set_state(LoopState.TOOL_DISPATCH)
        task = self._refresh_task()
        if task.cancel_requested:
            return

        async def _one(tc: dict[str, Any]) -> ToolResult:
            task_local = self._refresh_task()
            fn = tc.get("function") or {}
            name = str(fn.get("name") or "")
            call_id = str(tc.get("id") or f"call_{name}")
            if task_local.cancel_requested:
                return ToolResult(
                    tool_call_id=call_id,
                    tool_name=name,
                    status=ToolResultStatus.DENIED,
                    error_code="cancelled",
                    error_message="task cancelled",
                )
            if self._budget_exceeded(task_local):
                return ToolResult(
                    tool_call_id=call_id,
                    tool_name=name,
                    status=ToolResultStatus.DENIED,
                    error_code="budget_denied",
                    error_message="budget exhausted",
                )
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                args = {}
            spec = self.registry.get(name)
            tool_max = int(spec.max_concurrency) if spec else 1

            async def _run():
                self._set_state(LoopState.EXECUTING)
                self._emit("tool_execution_started", tool=name, tool_call_id=call_id)
                try:
                    self.audit.append(task_local.id, "tool_started", tool=name, tool_call_id=call_id)
                except Exception:
                    pass
                self.tool_ledger.append({"tool_call_id": call_id, "tool_name": name, "status": "started"})
                try:
                    self.store.ledger_append(
                        LedgerEntry(
                            task_id=task_local.id,
                            tool_call_id=call_id,
                            tool_name=name,
                            status=LedgerStatus.STARTED,
                        )
                    )
                except Exception:
                    pass
                result = await self.executor.execute(
                    tool_name=name,
                    arguments=args if isinstance(args, dict) else {},
                    tool_call_id=call_id,
                    task_context=self._policy_ctx(task_local),
                    task_id=task_local.id,
                    session_id=task_local.session_id,
                )
                self._emit(
                    "tool_execution_finished",
                    tool=name,
                    status=result.status.value,
                    code=result.error_code,
                )
                try:
                    self.audit.append(
                        task_local.id,
                        "tool_completed" if result.ok else "tool_failed",
                        tool=name,
                        tool_call_id=call_id,
                        status=result.status.value,
                        error_code=result.error_code,
                    )
                except Exception:
                    pass
                try:
                    le = self.store.ledger_get(task_local.id, call_id)
                    if le is not None:
                        le.status = LedgerStatus.COMPLETED if result.ok else LedgerStatus.FAILED
                        le.result_status = result.status.value
                        le.error_code = result.error_code
                        self.store.ledger_update(le)
                except Exception:
                    pass
                if result.status != ToolResultStatus.APPROVAL_REQUIRED:
                    t2 = self._refresh_task()
                    t2.tool_call_count += 1
                    self.store.update(t2)
                else:
                    self.pending_approvals.append(
                        PendingApproval(
                            tool_call_id=call_id,
                            tool_name=name,
                            arguments=args if isinstance(args, dict) else {},
                            policy_id=(result.metadata or {}).get("policy_id"),
                            reason=result.error_message or "",
                        )
                    )
                return result

            return await self.concurrency.run(
                task_id=task_local.id,
                tool_name=name or "_",
                tool_max_concurrency=tool_max,
                coro=_run(),
            )

        results = list(await asyncio.gather(*[_one(tc) for tc in tool_calls]))

        self._set_state(LoopState.OBSERVING)
        for result in results:
            msg = self._tool_message(result)
            self.history.add(msg)
            if self.memory is not None and self._task is not None:
                try:
                    self.memory.add(
                        MemoryRecord(
                            task_id=self._task.id,
                            session_id=self._task.session_id,
                            type="tool_observation",
                            content=msg.get("content"),
                            layer=MemoryLayer.OBSERVATION,
                            durability=MemoryDurability.TASK_LOCAL,
                            metadata={
                                "tool_call_id": result.tool_call_id,
                                "tool_name": result.tool_name,
                                "status": result.status.value,
                            },
                        )
                    )
                    self._emit("memory_written", tool=result.tool_name)
                except Exception as exc:
                    self._emit("memory_error", error=str(exc)[:120])

    def _tool_message(self, result: ToolResult) -> dict[str, Any]:
        payload = {
            "status": result.status.value,
            "error_code": result.error_code,
            "error_message": result.error_message,
            "output": result.output,
        }
        content = json.dumps(payload, ensure_ascii=False)
        return {
            "role": "tool",
            "tool_call_id": result.tool_call_id,
            "content": content,
        }


    def request_cancel(self) -> None:
        if self._task is None:
            return
        task = self._refresh_task()
        task.cancel_requested = True
        self.store.update(task)
        self._emit("cancel_requested")
        self._checkpoint("cancel_requested")

    def request_pause(self) -> None:
        if self._task is None:
            return
        task = self._refresh_task()
        try:
            if task.status == TaskStatus.RUNNING:
                self.store.transition(task.id, TaskStatus.PAUSED)
        except Exception:
            task.status = TaskStatus.PAUSED
            self.store.update(task)
        self._emit("pause_requested")
        self._checkpoint("pause")
        self._set_state(LoopState.PAUSED)

    def resume_from_checkpoint(self, checkpoint: Optional["Checkpoint"] = None) -> "Checkpoint":
        """Restore history/counters from checkpoint; does not auto-run cancelled tasks."""
        if self._task is None:
            raise RuntimeError("no task bound")
        if self.checkpoint_service is None:
            raise RuntimeError("no checkpoint store configured")
        task = self._refresh_task()
        if task.cancel_requested or task.status == TaskStatus.CANCELLED:
            raise RuntimeError("cancelled tasks cannot auto-resume")
        cp = checkpoint or self.checkpoint_service.load_latest(task.id)
        if cp is None:
            raise RuntimeError("no checkpoint found")
        if cp.cancel_requested:
            raise RuntimeError("checkpoint is cancelled")
        self._emit("resume_started", checkpoint_id=cp.checkpoint_id)
        self.checkpoint_service.apply_to_task(cp, task)
        self.store.update(task)
        self.history = ConversationHistory()
        for m in cp.history:
            if isinstance(m, dict):
                self.history.add(m)
        self.tool_ledger = list(cp.tool_ledger)
        self._started_monotonic = time.monotonic() - float(cp.wall_time_s or 0.0)
        self._task = task
        self._emit("resume_completed", checkpoint_id=cp.checkpoint_id)
        return cp

    def approve(self, tool_call_id: str) -> bool:
        """Mark a pending approval as approved (execution happens on next run continuation)."""
        for i, p in enumerate(self.pending_approvals):
            if p.tool_call_id == tool_call_id:
                self.pending_approvals.pop(i)
                self._emit("approval_granted", tool_call_id=tool_call_id)
                return True
        return False

    def deny_approval(self, tool_call_id: str) -> bool:
        for i, p in enumerate(self.pending_approvals):
            if p.tool_call_id == tool_call_id:
                self.pending_approvals.pop(i)
                self.history.add(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call_id,
                        "content": json.dumps(
                            {
                                "status": "denied",
                                "error_code": "approval_denied",
                                "error_message": "Operator denied approval",
                            }
                        ),
                    }
                )
                self._emit("approval_denied", tool_call_id=tool_call_id)
                return True
        return False
