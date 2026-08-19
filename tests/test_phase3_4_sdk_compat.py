"""Phase 3.4: OpenAI/SDK wire compatibility fixtures (mocked)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from uab.adapters.chatgpt import ChatGPTAdapter
from uab.browser.base import BrowserMode, PageHandle
from uab.core.provider import ProviderService
from uab.core.session import SessionManager
from uab.core.tool_protocol import FENCE_CLOSE, FENCE_OPEN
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


SHELL_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": "Run a shell command",
            "parameters": {
                "type": "object",
                "properties": {"cmd": {"type": "string"}},
                "required": ["cmd"],
            },
        },
    }
]


@pytest.fixture
def client():
    app = create_app(
        ProviderService(SessionManager(browser=FakeBrowser())),
        tool_translation_enabled=True,
    )
    with TestClient(app) as c:
        yield c


def test_models_endpoint_shape(client):
    r = client.get("/v1/models")
    assert r.status_code == 200
    body = r.json()
    assert body["object"] == "list"
    assert body["data"]
    m = body["data"][0]
    assert "id" in m and m["object"] == "model"
    caps = m["capabilities"]
    assert caps["chat"] is True
    assert caps["streaming"] is True
    assert "tools" in caps
    assert caps["tool_stream"] is False
    assert caps.get("tools_mode") in ("uab_translation", "disabled")


def test_python_style_chat_request(client):
    """Simulate openai.chat.completions.create wire body."""

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content="hello from gateway")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            r = client.post(
                "/v1/chat/completions",
                json={
                    "model": "chatgpt",
                    "messages": [{"role": "user", "content": "Hi"}],
                    "temperature": 0.2,
                    "user": "sdk-user",  # ignored harmlessly
                    "n": 1,
                },
            )
    assert r.status_code == 200
    body = r.json()
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["message"]["role"] == "assistant"
    assert body["choices"][0]["message"]["content"] == "hello from gateway"
    assert body["choices"][0]["finish_reason"] == "stop"
    # No DOM leakage
    assert "selector" not in json.dumps(body).lower()


def test_js_style_tools_request(client):
    web = (
        f"{FENCE_OPEN}\n"
        + json.dumps({"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "ls"}}]})
        + f"\n{FENCE_CLOSE}"
    )

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            r = client.post(
                "/v1/chat/completions",
                json={
                    "model": "chatgpt",
                    "messages": [{"role": "user", "content": "list"}],
                    "tools": SHELL_TOOLS,
                    "tool_choice": "auto",
                },
            )
    assert r.status_code == 200
    msg = r.json()["choices"][0]["message"]
    assert r.json()["choices"][0]["finish_reason"] == "tool_calls"
    tc = msg["tool_calls"][0]
    assert tc["type"] == "function"
    assert tc["function"]["name"] == "run_shell"
    assert isinstance(tc["function"]["arguments"], str)
    json.loads(tc["function"]["arguments"])


def test_role_tool_continuation(client):
    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content="files listed")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            r = client.post(
                "/v1/chat/completions",
                json={
                    "model": "chatgpt",
                    "session_id": "agent-1",
                    "messages": [
                        {"role": "user", "content": "list"},
                        {
                            "role": "assistant",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "run_shell",
                                        "arguments": '{"cmd":"ls"}',
                                    },
                                }
                            ],
                        },
                        {
                            "role": "tool",
                            "tool_call_id": "call_1",
                            "content": "a.txt",
                        },
                    ],
                    "tools": SHELL_TOOLS,
                },
            )
    assert r.status_code == 200
    assert "files" in r.json()["choices"][0]["message"]["content"]


def test_stream_done_marker(client):
    async def fake_stream(self, page, messages, **kw):
        yield "Hi"

    with patch.object(ChatGPTAdapter, "stream_message", new=fake_stream):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            r = client.post(
                "/v1/chat/completions",
                json={
                    "model": "chatgpt",
                    "stream": True,
                    "messages": [{"role": "user", "content": "x"}],
                },
            )
    assert r.status_code == 200
    assert "data:" in r.text
    assert "[DONE]" in r.text


def test_error_envelope(client):
    r = client.post(
        "/v1/chat/completions",
        json={"model": "chatgpt", "messages": []},
    )
    assert r.status_code == 400
    err = r.json()["error"]
    assert "code" in err and "message" in err
    assert err["type"] == "gateway_error"
    assert "retryable" in err


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_openapi_available(client):
    r = client.get("/openapi.json")
    assert r.status_code == 200
    spec = r.json()
    paths = spec.get("paths", {})
    assert "/v1/chat/completions" in paths
    assert "/v1/models" in paths
    assert "/health" in paths
