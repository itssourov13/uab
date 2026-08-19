"""Memory record types (Phase 4.10). Extensible, not cyber-hardcoded."""

from __future__ import annotations

import enum
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional


class MemoryLayer(str, enum.Enum):
    WORKING = "working"
    CONVERSATION = "conversation"
    TASK = "task"
    DURABLE = "durable"
    OBSERVATION = "observation"


class MemoryDurability(str, enum.Enum):
    EPHEMERAL = "ephemeral"
    TASK_LOCAL = "task_local"
    DURABLE = "durable"


@dataclass
class MemoryRecord:
    task_id: str
    type: str
    content: Any
    id: str = field(default_factory=lambda: f"mem_{uuid.uuid4().hex[:12]}")
    session_id: Optional[str] = None
    layer: MemoryLayer = MemoryLayer.TASK
    durability: MemoryDurability = MemoryDurability.TASK_LOCAL
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    schema_version: int = 1

    def touch(self) -> None:
        self.updated_at = time.time()


@dataclass
class ToolObservation:
    tool_call_id: str
    tool_name: str
    status: str
    content: Any = None
    summary: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)
    truncated: bool = False
