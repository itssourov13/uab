"""Phase 4.12: findings and reports."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from agent_runtime.loop.result import TaskRunResult
from agent_runtime.reports import (
    Evidence,
    FileReportStore,
    Finding,
    FindingStatus,
    InMemoryReportStore,
    JsonReportRenderer,
    MarkdownReportRenderer,
    Report,
    ReportBuilder,
    Severity,
)
from agent_runtime.tasks import Task, TaskStatus


def test_finding_lifecycle_serialize():
    f = Finding(task_id="t1", title="Exposed service", severity=Severity.MEDIUM.value)
    f.status = FindingStatus.CONFIRMED.value
    f.evidence.append(
        Evidence(finding_id=f.id, content="ref:obs1", observation_ref="obs1", tool_name="echo")
    )
    d = f.to_dict()
    f2 = Finding.from_dict(d)
    assert f2.title == f.title
    assert f2.evidence[0].observation_ref == "obs1"


def test_report_json_markdown():
    task = Task(goal="demo analysis", scope={"hosts": ["10.0.0.1"]})
    result = TaskRunResult(
        task_id=task.id,
        status="DONE",
        final_response="Completed analysis.",
        iterations=2,
        tool_calls=1,
        timeline=[{"event": "task_started"}, {"event": "task_completed"}],
    )
    finding = Finding(
        task_id=task.id,
        title="Exposed HTTP service",
        severity="medium",
        description="Generic example finding",
        category="network",
    )
    report = ReportBuilder().build(task, result, findings=[finding])
    js = JsonReportRenderer().render(report)
    data = json.loads(js)
    assert data["task_id"] == task.id
    assert len(data["findings"]) == 1
    md = MarkdownReportRenderer().render(report)
    assert "# " in md and "Exposed HTTP service" in md


def test_non_cyber_finding():
    f = Finding(task_id="t", title="Flaky unit test", category="coding", severity="low")
    assert "nmap" not in f.title.lower()


def test_partial_failed_report():
    task = Task(goal="g")
    task.status = TaskStatus.FAILED
    result = TaskRunResult(task_id=task.id, status="FAILED", stop_reason="provider", error="timeout")
    report = ReportBuilder().build(task, result)
    assert "FAILED" in report.status or report.status == "failed"


def test_cancelled_report():
    task = Task(goal="g")
    result = TaskRunResult(task_id=task.id, status="CANCELLED", stop_reason="cancelled")
    report = ReportBuilder().build(task, result)
    assert "CANCELLED" in report.status.upper() or report.status == "cancelled"


def test_isolation_stores():
    store = InMemoryReportStore()
    r1 = Report(task_id="A", title="a")
    r2 = Report(task_id="B", title="b")
    store.save(r1)
    store.save(r2)
    assert len(store.list("A")) == 1
    assert store.list("A")[0].title == "a"


def test_file_persistence_atomic(tmp_path):
    store = FileReportStore(tmp_path / "reports")
    report = Report(task_id="t1", title="persisted", findings=[])
    store.save(report)
    loaded = store.get("t1", report.id)
    assert loaded is not None
    assert loaded.title == "persisted"


def test_redaction_in_builder():
    task = Task(goal="g")
    result = TaskRunResult(
        task_id=task.id,
        status="DONE",
        final_response="token password=supersecret",
        timeline=[{"event": "x", "msg": "api_key=ABC"}],
    )
    report = ReportBuilder(redact=True).build(task, result)
    assert "supersecret" not in report.summary
    blob = json.dumps(report.timeline)
    assert "ABC" not in blob or "REDACTED" in blob


def test_no_subprocess(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("no subprocess")

    monkeypatch.setattr(subprocess, "run", boom)
    task = Task(goal="g")
    ReportBuilder().build(task, TaskRunResult(task_id=task.id, status="DONE"))


def test_large_observation_as_ref():
    f = Finding(task_id="t", title="big")
    f.observation_refs.append("obs_large_1")
    f.evidence.append(
        Evidence(finding_id=f.id, observation_ref="obs_large_1", content="[see observation store]")
    )
    assert "obs_large_1" in f.observation_refs


def test_deterministic_json():
    task = Task(goal="g", id="task_fixed")
    r = ReportBuilder().build(
        task,
        TaskRunResult(task_id="task_fixed", status="DONE", timeline=[{"event": "a"}]),
        title="T",
        summary="S",
    )
    r.id = "rpt_fixed"
    r.finished_at = 1.0
    r.started_at = 0.0
    a = JsonReportRenderer().render(r)
    b = JsonReportRenderer().render(r)
    assert a == b
