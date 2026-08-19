"""Lightweight size/token estimator (provider-agnostic)."""

from __future__ import annotations

from typing import Any


def estimate_chars(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, str):
        return len(value)
    if isinstance(value, (int, float, bool)):
        return len(str(value))
    if isinstance(value, dict):
        return sum(estimate_chars(k) + estimate_chars(v) for k, v in value.items()) + 2
    if isinstance(value, list):
        return sum(estimate_chars(v) for v in value) + 2
    return len(str(value))


def estimate_tokens(value: Any) -> int:
    """Conservative ~4 chars/token heuristic."""
    return max(1, (estimate_chars(value) + 3) // 4) if value else 0
