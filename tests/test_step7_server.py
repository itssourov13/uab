"""Step 7 validation: OpenAI-compatible HTTP server."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from uab.adapters.chatgpt import ChatGPTAdapter
from uab.browser.base import BrowserMode, PageHandle
from uab.core.provider import ProviderService
from uab.core.session import SessionManager
from uab.models.types import CompletionResult, ErrorInfo
from uab.server import create_app
from unittest.mock import MagicMock


class FakeBrowser(BrowserMode):
    def __init__(self):
        self._pages: dict[str, MagicMock] = {}
        self._started = True

    async def start(self) -> None:
        self._started = True

    async def stop(self) -> None:
        self._pages.clear()
        self._started = False

    async def is_healthy(self) -> bool:
        return self._started

    async def create_page(self, url: str, session_id: str) -> PageHandle:
        page = MagicMock()
        page.url = url
        page.is_closed = MagicMock(return_value=False)
        self._pages[session_id] = page
        return PageHandle(session_id=session_id, raw=page)

    async def get_page(self, session_id: str):
        page = self._pages.get(session_id)
        if page is None:
            return None
        return PageHandle(session_id=session_id, raw=page)

    async def close_page(self, session_id: str) -> None:
        self._pages.pop(session_id, None)

    async def list_pages(self) -> list[str]:
        return list(self._pages.keys())


@pytest.fixture
def client():
    browser = FakeBrowser()
    sm = SessionManager(browser=browser, default_provider="chatgpt")
    provider = ProviderService(sm)
    app = create_app(provider_service=provider)
    with TestClient(app) as c:
        yield c, provider


def test_health(client):
    c, _ = client
    r = c.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_list_models(client):
    c, _ = client
    r = c.get("/v1/models")
    assert r.status_code == 200
    data = r.json()
    assert data["object"] == "list"
    ids = [m["id"] for m in data["data"]]
    assert "chatgpt" in ids
    assert "gemini-2.5-pro" in ids
    assert "grok-3" in ids


def test_chat_completions_non_streaming(client):
    c, _ = client

    async def fake_send(self, page, messages, **kwargs):
        return CompletionResult(content="Hello from the bridge", finish_reason="stop")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            r = c.post(
                "/v1/chat/completions",
                json={
                    "model": "chatgpt",
                    "messages": [{"role": "user", "content": "Hi"}],
                    "stream": False,
                },
            )
    assert r.status_code == 200
    body = r.json()
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["message"]["content"] == "Hello from the bridge"
    assert body["choices"][0]["message"]["role"] == "assistant"


def test_chat_completions_streaming(client):
    c, _ = client

    async def fake_stream(self, page, messages, **kwargs):
        yield "Hel"
        yield "lo"

    with patch.object(ChatGPTAdapter, "stream_message", new=fake_stream):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            r = c.post(
                "/v1/chat/completions",
                json={
                    "model": "chatgpt",
                    "messages": [{"role": "user", "content": "Hi"}],
                    "stream": True,
                },
            )
    assert r.status_code == 200
    assert "text/event-stream" in r.headers.get("content-type", "")
    text = r.text
    assert "data: " in text
    assert "[DONE]" in text


def test_chat_completions_not_logged_in(client):
    c, _ = client

    async def fake_detect(self, page):
        return ErrorInfo(code="not_logged_in", message="Please log in", recoverable=True)

    with patch.object(ChatGPTAdapter, "detect_errors", new=fake_detect):
        r = c.post(
            "/v1/chat/completions",
            json={
                "model": "chatgpt",
                "messages": [{"role": "user", "content": "Hi"}],
            },
        )
    assert r.status_code == 401
    err = r.json()["error"]
    assert err["code"] == "not_logged_in"
    assert "log in" in err["message"].lower() or "Log" in err["message"] or "login" in err["message"].lower()


def test_chat_completions_invalid_body(client):
    c, _ = client
    r = c.post("/v1/chat/completions", content=b"not-json", headers={"Content-Type": "application/json"})
    assert r.status_code in (400, 422)
    if r.status_code == 400 and "error" in r.json():
        assert r.json()["error"]["code"] == "invalid_request"
