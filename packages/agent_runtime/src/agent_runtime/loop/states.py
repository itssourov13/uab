"""Autonomous loop states (Phase 4.9)."""

from __future__ import annotations

import enum


class LoopState(str, enum.Enum):
    IDLE = "IDLE"
    VALIDATING = "VALIDATING"
    REASONING = "REASONING"
    TOOL_DISPATCH = "TOOL_DISPATCH"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    EXECUTING = "EXECUTING"
    OBSERVING = "OBSERVING"
    CHECKPOINTING = "CHECKPOINTING"
    CONTINUING = "CONTINUING"
    FINALIZING = "FINALIZING"
    DONE = "DONE"
    PAUSED = "PAUSED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"


TERMINAL_STATES = frozenset(
    {
        LoopState.DONE,
        LoopState.CANCELLED,
        LoopState.FAILED,
        LoopState.TIMED_OUT,
    }
)
