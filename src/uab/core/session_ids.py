"""Session ID validation for Phase 2.6.

Session IDs are opaque client tokens for isolation — not paths, not code.
"""

from __future__ import annotations

import re
from typing import Optional

from uab.core.errors import GatewayError, INVALID_REQUEST

# Safe opaque ids: alnum, dash, underscore, dot; bounded length
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

MAX_SESSION_ID_LEN = 128

# Reject path-like or executable-looking material even if it slips past regex
_FORBIDDEN_SUBSTRINGS = (
    "..",
    "/",
    "\\",
    "\x00",
    " ",
)


def validate_session_id(session_id: Optional[str]) -> Optional[str]:
    """Return normalized session_id or None if omitted.

    Raises GatewayError for malformed / dangerous ids.
    """
    if session_id is None:
        return None
    if not isinstance(session_id, str):
        raise GatewayError(
            INVALID_REQUEST,
            "session_id must be a string",
            http_status=400,
        )
    sid = session_id.strip()
    if sid == "":
        raise GatewayError(
            INVALID_REQUEST,
            "session_id must not be empty",
            http_status=400,
        )
    if len(sid) > MAX_SESSION_ID_LEN:
        raise GatewayError(
            INVALID_REQUEST,
            f"session_id exceeds {MAX_SESSION_ID_LEN} characters",
            http_status=400,
        )
    for bad in _FORBIDDEN_SUBSTRINGS:
        if bad in sid:
            raise GatewayError(
                INVALID_REQUEST,
                "session_id contains forbidden characters",
                http_status=400,
            )
    if not _SESSION_ID_RE.match(sid):
        raise GatewayError(
            INVALID_REQUEST,
            "session_id must match [A-Za-z0-9._-]{1,128}",
            http_status=400,
        )
    return sid


def default_session_key(provider: str) -> str:
    """Internal key when client omits session_id — isolated per provider."""
    return f"default__{provider}"
