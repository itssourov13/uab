"""Task-local secret redaction registry."""

from __future__ import annotations

import re
from typing import Any

from agent_runtime.memory.redact import redact_text, redact_value


class SecretRedactor:
    def __init__(self) -> None:
        self._values: set[str] = set()

    def register(self, value: str) -> None:
        if value and len(value) >= 4:
            self._values.add(value)

    def clear(self) -> None:
        self._values.clear()

    def redact_text(self, text: str) -> str:
        out = redact_text(text or "")
        for v in sorted(self._values, key=len, reverse=True):
            if v in out:
                out = out.replace(v, "[REDACTED]")
        return out

    def redact(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, dict):
            return {k: self.redact(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.redact(v) for v in value]
        return redact_value(value)
