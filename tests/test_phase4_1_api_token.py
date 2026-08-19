"""Phase 4.1: optional API token (default off)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from uab.adapters.chatgpt import ChatGPTAdapter
from uab.browser.base import BrowserMode, PageHandle
from uab.core.auth import extract_bearer, resolve_api_token, token_ok
from uab.core.provider import ProviderService
from uab.core.session import SessionManager
from uab.models.types import CompletionResult
from uab.server import create_app


class FakeBrowser(BrowserMode):
    def __init__(self):
        self._pages = {}

    async def start(self): pass
    async def stop(self): self._pages.clear()
    async def is_healthy(self): return True
    async def create_page(self, url, session_id):
        page = MagicMock(url=url, is_closed=MagicMock(return_value=False))
        self._pages[session_id] = page
        return PageHandle(session_id=session_id, raw=page)
    async def get_page(self, session_id):
        p = self._pages.get(session_id)
        return PageHandle(session_id=session_id, raw=p) if p else None
    async def close_page(self, session_id): self._pages.pop(session_id, None)
    async def list_pages(self): return list(self._pages.keys())


def test_resolve_empty_disabled(monkeypatch):
    monkeypatch.delenv("UAB_API_TOKEN", raising=False)
    assert resolve_api_token("") is None
    assert resolve_api_token(None) is None


def test_resolve_env(monkeypatch):
    monkeypatch.setenv("UAB_API_TOKEN", "secret-env")
    assert resolve_api_token("") == "secret-env"


def test_token_ok():
    assert token_ok("abc", "abc")
    assert not token_ok("abc", "xyz")
    assert not token_ok("abc", None)


def test_extract_bearer():
    assert extract_bearer("Bearer tok") == "tok"
    assert extract_bearer("bearer tok") == "tok"
    assert extract_bearer(None) is None


def test_auth_off_by_default():
    app = create_app(ProviderService(SessionManager(browser=FakeBrowser())), api_token=None)
    with TestClient(app) as c:
        r = c.get("/v1/models")
    assert r.status_code == 200


def test_auth_rejects_without_token():
    app = create_app(
        ProviderService(SessionManager(browser=FakeBrowser())),
        api_token="test-secret",
    )
    with TestClient(app) as c:
        r = c.get("/v1/models")
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "security_denied"
        # health open
        assert c.get("/health").status_code == 200


def test_auth_accepts_bearer():
    app = create_app(
        ProviderService(SessionManager(browser=FakeBrowser())),
        api_token="test-secret",
    )
    with TestClient(app) as c:
        r = c.get("/v1/models", headers={"Authorization": "Bearer test-secret"})
    assert r.status_code == 200


def test_auth_accepts_x_api_key():
    app = create_app(
        ProviderService(SessionManager(browser=FakeBrowser())),
        api_token="test-secret",
    )
    with TestClient(app) as c:
        r = c.get("/v1/models", headers={"X-API-Key": "test-secret"})
    assert r.status_code == 200


def test_chat_with_token():
    app = create_app(
        ProviderService(SessionManager(browser=FakeBrowser())),
        api_token="s3cret",
    )

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content="ok")

    with TestClient(app) as c:
        with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
            with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
                r = c.post(
                    "/v1/chat/completions",
                    headers={"Authorization": "Bearer s3cret"},
                    json={"model": "chatgpt", "messages": [{"role": "user", "content": "hi"}]},
                )
    assert r.status_code == 200
