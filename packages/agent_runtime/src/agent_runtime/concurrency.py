"""Concurrency limits for tool dispatch (Phase 5.2)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ConcurrencyLimits:
    global_max: int = 8
    task_max: int = 4
    # per-tool overrides come from ToolSpec.max_concurrency

    def __post_init__(self) -> None:
        self.global_max = max(1, int(self.global_max))
        self.task_max = max(1, int(self.task_max))


class ConcurrencyScheduler:
    """Bounded scheduling: global → task → per-tool."""

    def __init__(self, limits: Optional[ConcurrencyLimits] = None):
        self.limits = limits or ConcurrencyLimits()
        self._global = asyncio.Semaphore(self.limits.global_max)
        self._task: dict[str, asyncio.Semaphore] = {}
        self._tool: dict[str, asyncio.Semaphore] = {}
        self._lock = asyncio.Lock()

    def _task_sem(self, task_id: str) -> asyncio.Semaphore:
        if task_id not in self._task:
            self._task[task_id] = asyncio.Semaphore(self.limits.task_max)
        return self._task[task_id]

    def _tool_sem(self, tool_name: str, max_c: int) -> asyncio.Semaphore:
        key = f"{tool_name}:{max_c}"
        if key not in self._tool:
            self._tool[key] = asyncio.Semaphore(max(1, max_c))
        return self._tool[key]

    async def run(
        self,
        *,
        task_id: str,
        tool_name: str,
        tool_max_concurrency: int,
        coro,
    ):
        tool_sem = self._tool_sem(tool_name, tool_max_concurrency)
        task_sem = self._task_sem(task_id)
        async with self._global:
            async with task_sem:
                async with tool_sem:
                    return await coro
