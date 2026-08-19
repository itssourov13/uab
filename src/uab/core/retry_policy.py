"""Bounded retry policy hooks (Phase 3.3).

Client owns retry loops. UAB may perform at most ONE internal parse retry
for malformed tool output when enabled — never recursive, never executes tools.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from uab.core.error_contract import (
    TOOL_CHOICE_UNSATISFIED,
    TOOL_PARSE_ERROR,
    canonicalize_code,
    is_retryable,
    retry_class,
)


@dataclass
class ParseRetryDecision:
    should_retry: bool
    reason: str = ""


def should_parse_retry(
    code: str,
    *,
    already_retried: bool,
    parse_retry_enabled: bool = True,
) -> ParseRetryDecision:
    """At most one internal re-ask for tool_parse_error / tool_choice_unsatisfied."""
    if not parse_retry_enabled or already_retried:
        return ParseRetryDecision(False, "disabled_or_already_retried")
    c = canonicalize_code(code)
    if c in (TOOL_PARSE_ERROR, TOOL_CHOICE_UNSATISFIED):
        return ParseRetryDecision(True, f"single_parse_retry:{c}")
    return ParseRetryDecision(False, "not_parse_retryable")


def client_should_retry(code: str) -> bool | str:
    """Hint for external agents (not used to auto-loop inside UAB)."""
    return retry_class(code)


def is_client_retryable(code: str) -> bool:
    return is_retryable(code)
