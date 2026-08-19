"""ToolRegistry — declaration registry only (Phase 4.6). Never executes tools."""

from __future__ import annotations

import copy
from typing import Iterable, Optional

from agent_runtime.tools.spec import ToolRegistrationError, ToolSpec


class ToolRegistry:
    """In-memory registry of ToolSpec. Deterministic list order by registration."""

    def __init__(self) -> None:
        self._order: list[str] = []
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if not isinstance(spec, ToolSpec):
            raise ToolRegistrationError(
                "invalid_spec", "register() expects a ToolSpec instance"
            )
        if spec.name in self._tools:
            raise ToolRegistrationError(
                "duplicate_name", f"Tool already registered: {spec.name}"
            )
        self._tools[spec.name] = spec
        self._order.append(spec.name)

    def unregister(self, name: str) -> bool:
        if name not in self._tools:
            return False
        del self._tools[name]
        self._order = [n for n in self._order if n != name]
        return True

    def get(self, name: str) -> Optional[ToolSpec]:
        return self._tools.get(name)

    def contains(self, name: str) -> bool:
        return name in self._tools

    def list_names(self) -> list[str]:
        return list(self._tools.keys())

    def list(self) -> list[ToolSpec]:
        # Return the frozen specs; callers cannot mutate dataclass fields
        return [self._tools[n] for n in self._order]

    def clear(self) -> None:
        self._tools.clear()
        self._order.clear()

    def names(self) -> list[str]:
        return list(self._order)

    def to_openai_tools(self) -> list[dict]:
        return [self._tools[n].to_openai_tool() for n in self._order]

    # Alias used by 4.4 tests
    def list_specs(self) -> list[ToolSpec]:
        return self.list()

    def register_many(self, specs: Iterable[ToolSpec]) -> None:
        for s in specs:
            self.register(s)
