"""Stable OpenAI-compatible error contract (Phase 3.3).

Provider-independent codes, HTTP mapping, and retry classification.
Never executes tools.
"""

from __future__ import annotations

from typing import Any, Optional

# Canonical codes
INVALID_REQUEST = "invalid_request"
INVALID_TOOL_CHOICE = "invalid_tool_choice"
TOOL_CHOICE_UNSATISFIED = "tool_choice_unsatisfied"
TOOL_PARSE_ERROR = "tool_parse_error"
UNKNOWN_TOOL = "unknown_tool"
INVALID_TOOL_ARGUMENTS = "invalid_tool_arguments"
DUPLICATE_TOOL_CALL = "duplicate_tool_call"
DUPLICATE_TOOL_RESULT = "duplicate_tool_result"
ORPHAN_TOOL_RESULT = "orphan_tool_result"
NOT_LOGGED_IN = "not_logged_in"
RATE_LIMITED = "rate_limited"
TIMEOUT = "timeout"
PROVIDER_UNAVAILABLE = "provider_unavailable"
EMPTY_RESPONSE = "empty_response"
STALE_RESPONSE = "stale_response"
SECURITY_DENIED = "security_denied"
INTERNAL = "internal_error"

# Map legacy / parser codes → canonical
_CODE_ALIASES = {
    "malformed_json": TOOL_PARSE_ERROR,
    "invalid_shape": TOOL_PARSE_ERROR,
    "empty_tool_calls": TOOL_PARSE_ERROR,
    "empty_tool_list": INVALID_REQUEST,
    "missing_name": TOOL_PARSE_ERROR,
    "missing_required_argument": INVALID_TOOL_ARGUMENTS,
    "invalid_argument_type": INVALID_TOOL_ARGUMENTS,
    "extra_argument": INVALID_TOOL_ARGUMENTS,
    "arguments_too_large": INVALID_TOOL_ARGUMENTS,
    "payload_too_large": INVALID_REQUEST,
    "depth_exceeded": INVALID_REQUEST,
    "too_many_tool_calls": INVALID_REQUEST,
    "duplicate_id": DUPLICATE_TOOL_CALL,
    "invalid_id": TOOL_PARSE_ERROR,
    "unknown_tool": UNKNOWN_TOOL,
    "tool_choice_unsatisfied": TOOL_CHOICE_UNSATISFIED,
    "invalid_tool_choice": INVALID_TOOL_CHOICE,
    "orphan_tool_result": ORPHAN_TOOL_RESULT,
    "duplicate_tool_result": DUPLICATE_TOOL_RESULT,
    "missing_tool_call_id": ORPHAN_TOOL_RESULT,
    "invalid_tool_call_id": ORPHAN_TOOL_RESULT,
    "not_logged_in": NOT_LOGGED_IN,
    "rate_limited": RATE_LIMITED,
    "rate_limit": RATE_LIMITED,
    "timeout": TIMEOUT,
    "load_error": TIMEOUT,
    "empty_response": EMPTY_RESPONSE,
    "stale_response": STALE_RESPONSE,
    "security_denied": SECURITY_DENIED,
    "provider_unavailable": PROVIDER_UNAVAILABLE,
    "transient_error": PROVIDER_UNAVAILABLE,
    "invalid_request": INVALID_REQUEST,
    "internal_error": INTERNAL,
}

# retryable: True | False | "conditional"
_RETRY_CLASS = {
    TIMEOUT: True,
    PROVIDER_UNAVAILABLE: True,
    EMPTY_RESPONSE: True,
    STALE_RESPONSE: True,
    RATE_LIMITED: True,
    TOOL_PARSE_ERROR: "conditional",  # client may re-ask model once
    TOOL_CHOICE_UNSATISFIED: "conditional",
    INVALID_REQUEST: False,
    INVALID_TOOL_CHOICE: False,
    UNKNOWN_TOOL: False,
    INVALID_TOOL_ARGUMENTS: False,
    DUPLICATE_TOOL_CALL: False,
    DUPLICATE_TOOL_RESULT: False,
    ORPHAN_TOOL_RESULT: False,
    SECURITY_DENIED: False,
    NOT_LOGGED_IN: False,  # needs human login, not blind retry
    INTERNAL: "conditional",
}

_HTTP_STATUS = {
    INVALID_REQUEST: 400,
    INVALID_TOOL_CHOICE: 400,
    TOOL_CHOICE_UNSATISFIED: 400,
    TOOL_PARSE_ERROR: 400,
    UNKNOWN_TOOL: 400,
    INVALID_TOOL_ARGUMENTS: 400,
    DUPLICATE_TOOL_CALL: 400,
    DUPLICATE_TOOL_RESULT: 400,
    ORPHAN_TOOL_RESULT: 400,
    NOT_LOGGED_IN: 401,
    SECURITY_DENIED: 403,
    RATE_LIMITED: 429,
    TIMEOUT: 504,
    PROVIDER_UNAVAILABLE: 503,
    EMPTY_RESPONSE: 503,
    STALE_RESPONSE: 503,
    INTERNAL: 500,
}


def canonicalize_code(code: str) -> str:
    c = (code or "").strip()
    return _CODE_ALIASES.get(c, _CODE_ALIASES.get(c.lower(), c or INTERNAL))


def retry_class(code: str) -> bool | str:
    return _RETRY_CLASS.get(canonicalize_code(code), False)


def is_retryable(code: str) -> bool:
    r = retry_class(code)
    return r is True


def http_status_for(code: str, default: int = 500) -> int:
    return _HTTP_STATUS.get(canonicalize_code(code), default)


def sanitize_error_message(message: str, *, max_len: int = 500) -> str:
    """Bound and redact obvious secret patterns from error text."""
    text = (message or "").strip()
    # Crude redaction — not a security boundary, just avoid accidental leakage
    for needle in ("cookie", "authorization:", "bearer ", "api_key", "apikey", "password="):
        if needle in text.lower():
            text = "[redacted sensitive detail]"
            break
    if len(text) > max_len:
        text = text[: max_len - 3] + "..."
    return text


def build_error_body(
    code: str,
    message: str,
    *,
    recoverable: Optional[bool] = None,
    retryable: Optional[bool | str] = None,
    retry_after: Optional[float] = None,
    provider: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    code = canonicalize_code(code)
    rc = retry_class(code) if retryable is None else retryable
    if recoverable is None:
        # Human-fixable states (login) are recoverable but not auto-retryable
        recoverable = rc is True or rc == "conditional" or code == NOT_LOGGED_IN
    body: dict[str, Any] = {
        "error": {
            "code": code,
            "type": "gateway_error",
            "message": sanitize_error_message(message),
            "recoverable": bool(recoverable),
            "retryable": rc if isinstance(rc, str) else bool(rc),
            "param": None,
        }
    }
    err = body["error"]
    if provider:
        err["provider"] = provider
    if retry_after is not None:
        err["retry_after"] = float(retry_after)
    if details:
        # Drop oversized detail values
        safe: dict[str, Any] = {}
        for k, v in details.items():
            if k in ("arguments", "tools", "cookies", "headers"):
                continue
            s = str(v)
            safe[k] = s[:200] if len(s) > 200 else v
        if safe:
            err["details"] = safe
    return body
