"""Lightweight in-process loop events (no external telemetry required)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass
class LoopEvent:
    name: str
    task_id: str
    data: dict[str, Any] = field(default_factory=dict)


EventSink = Callable[[LoopEvent], None]


def null_sink(event: LoopEvent) -> None:
    return None
