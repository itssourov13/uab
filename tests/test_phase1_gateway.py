"""Phase 1: OpenAI body tolerance, structured errors, normalization."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from uab.adapters.chatgpt import ChatGPTAdapter
from uab.browser.base import BrowserMode, PageHandle
from uab.core.errors import GatewayError, NOT_LOGGED_IN, RATE_LIMITED
from uab.core.provider import ProviderService
from uab.core.security import SecurityConfig, SecurityPolicy
from uab.core.session import SessionManager
from uab.models.types import CompletionResult, ErrorInfo
from uab.server import create_app, parse_chat_completion_body


class FakeBrowser(BrowserMode):
    def __init__(self):
        self._pages: dict = {}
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
        yield c


def test_parse_accepts_tools_without_error():
    body = {
        "model": "chatgpt",
        "messages": [{"role": "user", "content": "hi"}],
        "tools": [{"type": "function", "function": {"name": "run", "parameters": {}}}],
        "tool_choice": "auto",
        "stream": False,
    }
    req, sid, force = parse_chat_completion_body(body)
    assert req.model == "chatgpt"
    # Phase 2.2: tools are first-class on the request
    assert req.tools is not None and req.tools[0]["function"]["name"] == "run"
    assert req.tool_choice == "auto"


def test_parse_multipart_content():
    body = {
        "model": "grok",
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "hello"},
                    {"type": "image_url", "image_url": {"url": "http://x"}},
                ],
            }
        ],
    }
    req, _, _ = parse_chat_completion_body(body)
    assert "hello" in req.messages[0].content


def test_parse_rejects_empty_messages():
    with pytest.raises(GatewayError) as ei:
        parse_chat_completion_body({"model": "chatgpt", "messages": []})
    assert ei.value.code == "invalid_request"
    assert ei.value.http_status == 400


def test_chat_with_tools_returns_200_not_500(client):
    async def fake_send(self, page, messages, **kwargs):
        return CompletionResult(content="ok without tools", finish_reason="stop")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            r = client.post(
                "/v1/chat/completions",
                json={
                    "model": "chatgpt",
                    "messages": [{"role": "user", "content": "run a tool"}],
                    "tools": [
                        {
                            "type": "function",
                            "function": {
                                "name": "terminal",
                                "description": "run",
                                "parameters": {"type": "object", "properties": {}},
                            },
                        }
                    ],
                    "tool_choice": "auto",
                },
            )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["message"]["content"] == "ok without tools"


def test_not_logged_in_structured_error(client):
    async def fake_detect(self, page):
        return ErrorInfo(code="not_logged_in", message="Please log in", recoverable=True)

    with patch.object(ChatGPTAdapter, "detect_errors", new=fake_detect):
        r = client.post(
            "/v1/chat/completions",
            json={"model": "chatgpt", "messages": [{"role": "user", "content": "hi"}]},
        )
    assert r.status_code == 401
    err = r.json()["error"]
    assert err["code"] == NOT_LOGGED_IN
    assert err["code"] == NOT_LOGGED_IN
    assert err["type"] in (NOT_LOGGED_IN, "gateway_error")
    assert err.get("recoverable") is True


def test_rate_limit_structured_error(client):
    browser = FakeBrowser()
    sm = SessionManager(browser=browser, default_provider="chatgpt")
    policy = SecurityPolicy(SecurityConfig(rate_limit_per_minute=0))  # always block
    # rate_limit_per_minute 0 means any record will block on next check - actually
    # check happens before record; with 0, len(window) >= 0 is True always
    provider = ProviderService(sm, security=policy)
    app = create_app(provider_service=provider)
    with TestClient(app) as c:
        r = c.post(
            "/v1/chat/completions",
            json={"model": "chatgpt", "messages": [{"role": "user", "content": "hi"}]},
        )
    assert r.status_code == 429
    assert r.json()["error"]["code"] == RATE_LIMITED


def test_models_advertise_tools_true_by_default(client):
    r = client.get("/v1/models")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data
    # Phase 2.4: translation path enabled by default
    assert data[0]["capabilities"]["tools"] is True
    assert data[0]["capabilities"]["tool_stream"] is False
    assert data[0]["capabilities"]["chat"] is True


def test_health_phase(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json().get("phase") in (1, "2.4", 2.4)


def test_invalid_json_structured(client):
    r = client.post(
        "/v1/chat/completions",
        content=b"not-json",
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_request"
