"""Report persistence (Phase 4.12)."""

from __future__ import annotations

import json
import os
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from agent_runtime.memory.redact import redact_value
from agent_runtime.reports.models import Report


class ReportStore(ABC):
    @abstractmethod
    def save(self, report: Report) -> Report:
        ...

    @abstractmethod
    def get(self, task_id: str, report_id: str) -> Optional[Report]:
        ...

    @abstractmethod
    def list(self, task_id: str) -> list[Report]:
        ...


class InMemoryReportStore(ReportStore):
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._data: dict[str, dict[str, Report]] = {}

    def save(self, report: Report) -> Report:
        with self._lock:
            self._data.setdefault(report.task_id, {})[report.id] = report
            return report

    def get(self, task_id: str, report_id: str) -> Optional[Report]:
        with self._lock:
            r = (self._data.get(task_id) or {}).get(report_id)
            return Report.from_dict(r.to_dict()) if r else None

    def list(self, task_id: str) -> list[Report]:
        with self._lock:
            return [Report.from_dict(r.to_dict()) for r in (self._data.get(task_id) or {}).values()]


class FileReportStore(ReportStore):
    def __init__(self, root: str | Path, *, redact: bool = True):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._redact = redact

    def _dir(self, task_id: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in task_id)[:128]
        d = self.root / safe
        d.mkdir(parents=True, exist_ok=True)
        return d

    def save(self, report: Report) -> Report:
        with self._lock:
            path = self._dir(report.task_id) / f"{report.id}.json"
            data = report.to_dict()
            if self._redact:
                data = redact_value(data)
            tmp = path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
            return report

    def get(self, task_id: str, report_id: str) -> Optional[Report]:
        path = self._dir(task_id) / f"{report_id}.json"
        if not path.is_file():
            return None
        with open(path, encoding="utf-8") as f:
            return Report.from_dict(json.load(f))

    def list(self, task_id: str) -> list[Report]:
        d = self._dir(task_id)
        out = []
        for p in d.glob("rpt_*.json"):
            with open(p, encoding="utf-8") as f:
                out.append(Report.from_dict(json.load(f)))
        return out
