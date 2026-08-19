"""Phase 2.5: streaming policy with tools — buffer, validate, emit complete tool_calls only."""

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
from uab.models.types import ChatCompletionRequest, ChatMessage, CompletionResult, Role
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
            "parameters": {
                "type": "object",
                "properties": {"cmd": {"type": "string"}},
                "required": ["cmd"],
            },
        },
    }
]


def _fence(obj):
    return f"{FENCE_OPEN}\n{json.dumps(obj)}\n{FENCE_CLOSE}"


@pytest.fixture
def service():
    return ProviderService(SessionManager(browser=FakeBrowser()))


@pytest.fixture
def client(service):
    app = create_app(service, tool_translation_enabled=True)
    with TestClient(app) as c:
        yield c


@pytest.mark.asyncio
async def test_stream_false_tools(service):
    web = _fence({"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "ls"}}]})

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            resp = await service.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                    stream=False,
                )
            )
    assert resp.choices[0].finish_reason == "tool_calls"


@pytest.mark.asyncio
async def test_stream_false_no_tools(service):
    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content="hi")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            resp = await service.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    stream=False,
                )
            )
    assert resp.choices[0].message.content == "hi"


@pytest.mark.asyncio
async def test_stream_true_no_tools_regression(service):
    async def fake_stream(self, page, messages, **kw):
        yield "Hel"
        yield "lo"

    with patch.object(ChatGPTAdapter, "stream_message", new=fake_stream):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            gen = await service.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    stream=True,
                )
            )
            chunks = []
            async for c in gen:
                chunks.append(c)
    texts = [c.choices[0].delta.content for c in chunks if c.choices[0].delta.content]
    assert "Hel" in texts and "lo" in texts


@pytest.mark.asyncio
async def test_stream_true_valid_tool_call(service):
    web = _fence({"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "pwd"}}]})

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web)

    # stream+tools must use send_message (buffered), NOT stream_message
    stream_called = {"n": 0}

    async def fake_stream(self, page, messages, **kw):
        stream_called["n"] += 1
        yield "partial"

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "stream_message", new=fake_stream):
            with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
                gen = await service.chat_completion(
                    ChatCompletionRequest(
                        model="chatgpt",
                        messages=[ChatMessage(role=Role.USER, content="x")],
                        tools=SHELL_TOOLS,
                        stream=True,
                    )
                )
                chunks = []
                async for c in gen:
                    chunks.append(c)
    assert stream_called["n"] == 0
    finals = [c for c in chunks if c.choices[0].finish_reason == "tool_calls"]
    assert finals
    tcs = finals[-1].choices[0].delta.tool_calls
    assert tcs and tcs[0]["function"]["name"] == "run_shell"


@pytest.mark.asyncio
async def test_stream_true_multiple_tool_calls(service):
    web = _fence(
        {
            "tool_calls": [
                {"name": "run_shell", "arguments": {"cmd": "a"}},
                {"name": "run_shell", "arguments": {"cmd": "b"}},
            ]
        }
    )

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            gen = await service.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                    stream=True,
                )
            )
            chunks = [c async for c in gen]
    finals = [c for c in chunks if c.choices[0].delta.tool_calls]
    assert len(finals[-1].choices[0].delta.tool_calls) == 2


@pytest.mark.asyncio
async def test_stream_malformed_block(service):
    web = f"{FENCE_OPEN}\n{{bad\n{FENCE_CLOSE}"

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            gen = await service.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                    stream=True,
                )
            )
            chunks = [c async for c in gen]
    # Safe failure — finish stop, no tool_calls
    assert any(c.choices[0].finish_reason == "stop" for c in chunks)
    assert not any(c.choices[0].delta.tool_calls for c in chunks)


@pytest.mark.asyncio
async def test_stream_unknown_tool(service):
    web = _fence({"tool_calls": [{"name": "nope", "arguments": {}}]})

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            gen = await service.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                    stream=True,
                )
            )
            chunks = [c async for c in gen]
    assert not any(c.choices[0].delta.tool_calls for c in chunks)


def test_http_sse_stream_tools(client):
    web = _fence({"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "id"}}]})

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            r = client.post(
                "/v1/chat/completions",
                json={
                    "model": "chatgpt",
                    "messages": [{"role": "user", "content": "x"}],
                    "tools": SHELL_TOOLS,
                    "stream": True,
                },
            )
    assert r.status_code == 200
    assert "[DONE]" in r.text
    assert "tool_calls" in r.text
    assert "run_shell" in r.text
    # Should not look like progressive partial JSON fragments of the fence
    assert FENCE_OPEN not in r.text


def test_capabilities_tool_stream_false(client):
    r = client.get("/v1/models")
    assert r.json()["data"][0]["capabilities"]["tool_stream"] is False
    assert r.json()["data"][0]["capabilities"]["tools"] is True


@pytest.mark.asyncio
async def test_no_subprocess(service, monkeypatch):
    import subprocess

    def boom(*a, **k):
        raise AssertionError("exec")

    monkeypatch.setattr(subprocess, "run", boom)

    web = _fence(
        {"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "nmap -sV x"}}]}
    )

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            gen = await service.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                    stream=True,
                )
            )
            chunks = [c async for c in gen]
    assert any(c.choices[0].delta.tool_calls for c in chunks)
