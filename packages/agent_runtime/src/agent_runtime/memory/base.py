"""MemoryProvider hook for Phase 4.10 (placeholder)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class MemoryProvider(ABC):
    @abstractmethod
    async def load(self, task_id: str) -> Any:
        ...

    @abstractmethod
    async def save(self, task_id: str, data: Any) -> None:
        ...
