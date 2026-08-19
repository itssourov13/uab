"""ReportBuilder — deterministic assembly from task run data (Phase 4.12)."""

from __future__ import annotations

import time
from typing import Any, Optional

from agent_runtime.loop.result import TaskRunResult
from agent_runtime.memory.redact import redact_value
from agent_runtime.reports.models import Finding, Report
from agent_runtime.tasks.model import Task


class ReportBuilder:
    def __init__(self, *, redact: bool = True):
        self.redact = redact

    def build(
        self,
        task: Task,
        result: Optional[TaskRunResult] = None,
        *,
        findings: Optional[list[Finding]] = None,
        title: Optional[str] = None,
        summary: Optional[str] = None,
        timeline: Optional[list[dict[str, Any]]] = None,
    ) -> Report:
        findings = list(findings or [])
        tl = list(timeline or (result.timeline if result else []) or [])
        if self.redact:
            tl = redact_value(tl)

        stats = {
            "findings_count": len(findings),
            "timeline_events": len(tl),
            "iterations": result.iterations if result else task.iteration_count,
            "tool_calls": result.tool_calls if result else task.tool_call_count,
            "stop_reason": result.stop_reason if result else "",
        }

        status = "completed"
        if result:
            status = result.status.lower()
        elif hasattr(task.status, "value"):
            status = task.status.value

        summary_text = summary
        if not summary_text and result and result.final_response:
            summary_text = result.final_response[:2000]
        if not summary_text:
            summary_text = f"Task {task.id} ended with status={status}"

        report = Report(
            task_id=task.id,
            title=title or f"Report: {task.goal[:80]}",
            status=status,
            summary=summary_text or "",
            findings=findings,
            timeline=tl,
            statistics=stats,
            scope=dict(task.scope or {}),
            policy_id=task.policy_profile,
            started_at=task.created_at.timestamp() if hasattr(task.created_at, "timestamp") else None,
            finished_at=time.time(),
            metadata={
                "session_id": task.session_id,
                "error": result.error if result else task.error_message,
            },
        )
        if self.redact:
            report.summary = redact_value(report.summary)
        return report
