"""Minimal final task result (full reports = Phase 4.12)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class TaskRunResult:
    task_id: str
    status: str
    final_response: Optional[str] = None
    iterations: int = 0
    tool_calls: int = 0
    stop_reason: str = ""
    timeline: list[dict[str, Any]] = field(default_factory=list)
    error: Optional[str] = None
