"""Minimal loop interface placeholder (not implemented in 4.4)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class AgentLoop(ABC):
    @abstractmethod
    async def run(self, task: Any) -> Any:
        raise NotImplementedError("Agent loop is Phase 4.9+")
