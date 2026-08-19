"""Optional API token auth for the gateway (Phase 4.1).

OFF when api_token is empty/None. Does not execute tools.
"""

from __future__ import annotations

import os
import secrets
from typing import Optional

from fastapi import Request
from fastapi.responses import JSONResponse

from uab.core.error_contract import SECURITY_DENIED, build_error_body


def resolve_api_token(config_token: Optional[str] = None) -> Optional[str]:
    """Prefer env UAB_API_TOKEN, then config. Empty → auth disabled."""
    env = os.environ.get("UAB_API_TOKEN", "").strip()
    if env:
        return env
    if config_token is not None and str(config_token).strip():
        return str(config_token).strip()
    return None


def extract_bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


def token_ok(expected: str, provided: Optional[str]) -> bool:
    if not provided:
        return False
    return secrets.compare_digest(expected, provided)


async def api_token_middleware(request: Request, call_next, expected_token: Optional[str]):
    """If expected_token set, require Bearer token on /v1/* (health stays open)."""
    if not expected_token:
        return await call_next(request)

    path = request.url.path or ""
    if path == "/health" or path.startswith("/docs") or path.startswith("/openapi") or path.startswith("/redoc"):
        return await call_next(request)

    if path.startswith("/v1/"):
        auth = request.headers.get("authorization")
        provided = extract_bearer(auth)
        # Also accept x-api-key for SDK convenience
        if not provided:
            provided = request.headers.get("x-api-key")
        if not token_ok(expected_token, provided):
            body = build_error_body(
                SECURITY_DENIED,
                "Invalid or missing API token. Set Authorization: Bearer <token> or X-API-Key.",
            )
            return JSONResponse(status_code=403, content=body)

    return await call_next(request)
