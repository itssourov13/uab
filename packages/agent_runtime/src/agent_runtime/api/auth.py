"""Control API authentication — separate from UAB gateway auth."""

from __future__ import annotations

import hmac
from typing import Any, Callable, Optional

from fastapi import Header, HTTPException, Request, status


class ControlAuth:
    def __init__(
        self,
        token: Optional[str] = None,
        *,
        require_auth_non_loopback: bool = True,
        # token -> principal_id for static bearer mapping (dev/tests)
        principal_map: Optional[dict[str, str]] = None,
        api_key_resolver: Optional[Callable[[str], Any]] = None,
    ):
        self.token = token or None
        self.require_auth_non_loopback = require_auth_non_loopback
        self.principal_map = dict(principal_map or {})
        self.api_key_resolver = api_key_resolver
        # default map single token to a default principal if set
        if self.token and self.token not in self.principal_map:
            self.principal_map[self.token] = self.principal_map.get(self.token) or "prin_default"

    def _client_is_loopback(self, request: Request) -> bool:
        host = (request.client.host if request.client else "") or ""
        return host in ("127.0.0.1", "::1", "localhost", "testclient")

    def dependency(self):
        async def _check(
            request: Request,
            authorization: Optional[str] = Header(default=None),
        ):
            need = bool(self.token) or bool(self.api_key_resolver) or bool(self.principal_map)
            if not need and self.require_auth_non_loopback and not self._client_is_loopback(request):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail={"code": "authentication_failed", "message": "Authentication required"},
                )
            if not need:
                request.state.principal_id = None
                return True
            if not authorization or not authorization.lower().startswith("bearer "):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail={"code": "authentication_failed", "message": "Missing or invalid Authorization header"},
                )
            provided = authorization.split(" ", 1)[1].strip()
            principal_id = None
            # API key path
            if self.api_key_resolver and provided.startswith("uab_"):
                rec = self.api_key_resolver(provided)
                if rec is None:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail={"code": "authentication_failed", "message": "Invalid API token"},
                    )
                principal_id = getattr(rec, "principal_id", None) or getattr(
                    getattr(rec, "service", None), "principal_id", None
                )
                request.state.api_key_id = getattr(rec, "id", None)
                request.state.api_key_permissions = list(getattr(rec, "permissions", None) or [])
                request.state.api_key_project_id = getattr(rec, "project_id", None)
            else:
                # Static token / principal map
                if self.token and not hmac.compare_digest(
                    provided.encode("utf-8"), self.token.encode("utf-8")
                ):
                    # try principal_map keys as tokens
                    if provided not in self.principal_map:
                        raise HTTPException(
                            status_code=status.HTTP_401_UNAUTHORIZED,
                            detail={"code": "authentication_failed", "message": "Invalid API token"},
                        )
                principal_id = self.principal_map.get(provided)
                if principal_id is None and self.token and hmac.compare_digest(
                    provided.encode("utf-8"), self.token.encode("utf-8")
                ):
                    principal_id = self.principal_map.get(self.token, "prin_default")
                if principal_id is None and provided in self.principal_map:
                    principal_id = self.principal_map[provided]
                if principal_id is None:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail={"code": "authentication_failed", "message": "Invalid API token"},
                    )
            request.state.principal_id = principal_id
            return True

        return _check
