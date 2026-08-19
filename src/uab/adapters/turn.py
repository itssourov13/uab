"""Shared turn-detection helpers for provider adapters (Phase 2.7).

Provider-specific selectors stay in each adapter; this module only provides
bounded-wait utilities for readiness, completion, and stale-response checks.
Never executes tools.
"""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, Optional

from uab.core.logging import get_logger
from uab.models.types import ErrorInfo

logger = get_logger("adapters.turn")


async def wait_for_condition(
    predicate: Callable[[], Awaitable[bool]],
    *,
    timeout: float,
    poll_interval: float = 0.35,
    label: str = "condition",
) -> bool:
    """Poll until predicate is true or timeout. Returns True if met."""
    elapsed = 0.0
    while elapsed < timeout:
        try:
            if await predicate():
                return True
        except Exception as exc:
            logger.debug("%s poll error: %s", label, exc)
        await asyncio.sleep(poll_interval)
        elapsed += poll_interval
    return False


async def wait_for_text_change(
    get_text: Callable[[], Awaitable[str]],
    baseline: str,
    *,
    timeout: float,
    poll_interval: float = 0.35,
    min_length: int = 1,
) -> Optional[str]:
    """Wait until assistant text differs from baseline and is non-empty.

    Returns the new text, or None on timeout.
    """
    baseline_norm = (baseline or "").strip()

    async def _changed() -> bool:
        current = (await get_text() or "").strip()
        if len(current) < min_length:
            return False
        if current == baseline_norm:
            return False
        # Prefer growth or wholesale replacement
        if baseline_norm and current.startswith(baseline_norm) and len(current) <= len(baseline_norm):
            return False
        return True

    ok = await wait_for_condition(
        _changed, timeout=timeout, poll_interval=poll_interval, label="text_change"
    )
    if not ok:
        return None
    return (await get_text() or "").strip()


def classify_empty_or_stale(
    content: str,
    baseline: str,
) -> Optional[ErrorInfo]:
    """Return ErrorInfo if response is empty or identical to pre-send snapshot."""
    text = (content or "").strip()
    base = (baseline or "").strip()
    if not text:
        return ErrorInfo(
            code="empty_response",
            message="Provider returned an empty assistant response for this turn",
            recoverable=True,
        )
    if base and text == base:
        return ErrorInfo(
            code="stale_response",
            message="Extracted text matches the previous turn; possible stale DOM content",
            recoverable=True,
        )
    return None


async def stable_text(
    get_text: Callable[[], Awaitable[str]],
    *,
    stable_for: float = 0.8,
    poll_interval: float = 0.25,
    timeout: float = 30.0,
) -> str:
    """Wait until text stops changing for ``stable_for`` seconds (bounded)."""
    elapsed = 0.0
    last = (await get_text() or "").strip()
    stable_elapsed = 0.0
    while elapsed < timeout:
        await asyncio.sleep(poll_interval)
        elapsed += poll_interval
        current = (await get_text() or "").strip()
        if current == last and current:
            stable_elapsed += poll_interval
            if stable_elapsed >= stable_for:
                return current
        else:
            last = current
            stable_elapsed = 0.0
    return last
