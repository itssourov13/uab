"""Per-task conversation history (runtime-owned)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ConversationHistory:
    messages: list[dict[str, Any]] = field(default_factory=list)

    def add(self, message: dict[str, Any]) -> None:
        self.messages.append(dict(message))

    def snapshot(self) -> list[dict[str, Any]]:
        return [dict(m) for m in self.messages]
