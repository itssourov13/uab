"""In-memory MemoryProvider with task isolation (Phase 4.10)."""

from __future__ import annotations

import threading
from typing import Any, Optional

from agent_runtime.memory.redact import redact_value
from agent_runtime.memory.types import MemoryDurability, MemoryLayer, MemoryRecord


class MemoryProvider:
    """Task-isolated store. Default backend is process-local (no external DB)."""

    def __init__(self, *, redact: bool = True):
        self._lock = threading.RLock()
        self._by_task: dict[str, dict[str, MemoryRecord]] = {}
        self._redact = redact

    def add(self, record: MemoryRecord) -> MemoryRecord:
        with self._lock:
            if self._redact:
                record.content = redact_value(record.content)
            record.touch()
            bucket = self._by_task.setdefault(record.task_id, {})
            bucket[record.id] = record
            return record

    def get(self, task_id: str, memory_id: str) -> Optional[MemoryRecord]:
        with self._lock:
            return self._by_task.get(task_id, {}).get(memory_id)

    def update(self, record: MemoryRecord) -> MemoryRecord:
        with self._lock:
            bucket = self._by_task.get(record.task_id)
            if not bucket or record.id not in bucket:
                raise KeyError(record.id)
            if self._redact:
                record.content = redact_value(record.content)
            record.touch()
            bucket[record.id] = record
            return record

    def delete(self, task_id: str, memory_id: str) -> bool:
        with self._lock:
            bucket = self._by_task.get(task_id)
            if not bucket or memory_id not in bucket:
                return False
            del bucket[memory_id]
            return True

    def clear(self, task_id: str) -> None:
        with self._lock:
            self._by_task.pop(task_id, None)

    def list(
        self,
        task_id: str,
        *,
        layer: Optional[MemoryLayer] = None,
        durability: Optional[MemoryDurability] = None,
        type: Optional[str] = None,
    ) -> list[MemoryRecord]:
        with self._lock:
            items = list(self._by_task.get(task_id, {}).values())
        if layer is not None:
            items = [r for r in items if r.layer == layer]
        if durability is not None:
            items = [r for r in items if r.durability == durability]
        if type is not None:
            items = [r for r in items if r.type == type]
        items.sort(key=lambda r: r.created_at)
        return items

    def search(self, task_id: str, query: str, *, limit: int = 20) -> list[MemoryRecord]:
        q = (query or "").lower().strip()
        if not q:
            return []
        out: list[MemoryRecord] = []
        for r in self.list(task_id):
            blob = f"{r.type} {r.content} {r.metadata}".lower()
            if q in blob:
                out.append(r)
            if len(out) >= limit:
                break
        return out
