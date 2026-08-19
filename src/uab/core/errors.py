"""GatewayError — thin wrapper over Phase 3.3 error_contract."""

from __future__ import annotations

from typing import Any, Optional

from uab.core.error_contract import (
    EMPTY_RESPONSE,
    INTERNAL,
    INVALID_REQUEST,
    NOT_LOGGED_IN,
    PROVIDER_UNAVAILABLE,
    RATE_LIMITED,
    SECURITY_DENIED,
    STALE_RESPONSE,
    TIMEOUT,
    build_error_body,
    canonicalize_code,
    http_status_for,
    retry_class,
    sanitize_error_message,
)


class GatewayError(Exception):
    """Raised by ProviderService / server for mapped API failures."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        http_status: Optional[int] = None,
        recoverable: Optional[bool] = None,
        provider: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
        retry_after: Optional[float] = None,
    ):
        code = canonicalize_code(code)
        message = sanitize_error_message(message)
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status if http_status is not None else http_status_for(code)
        rc = retry_class(code)
        if recoverable is None:
            from uab.core.error_contract import NOT_LOGGED_IN as _NLI
            recoverable = rc is True or rc == "conditional" or code == _NLI
        self.recoverable = bool(recoverable)
        self.retryable = rc if isinstance(rc, str) else bool(rc)
        self.provider = provider
        self.details = details or {}
        self.retry_after = retry_after

    def to_openai_error_body(self) -> dict[str, Any]:
        return build_error_body(
            self.code,
            self.message,
            recoverable=self.recoverable,
            retryable=self.retryable,
            retry_after=self.retry_after,
            provider=self.provider,
            details=self.details,
        )


# Re-export canonical names used elsewhere
NOT_LOGGED_IN = NOT_LOGGED_IN
RATE_LIMITED = RATE_LIMITED
TIMEOUT = TIMEOUT
PROVIDER_UNAVAILABLE = PROVIDER_UNAVAILABLE
SECURITY_DENIED = SECURITY_DENIED
INVALID_REQUEST = INVALID_REQUEST
INTERNAL = INTERNAL


def map_adapter_error_code(code: str, message: str, provider: Optional[str] = None) -> GatewayError:
    c = canonicalize_code(code)
    return GatewayError(c, message or c, provider=provider)
