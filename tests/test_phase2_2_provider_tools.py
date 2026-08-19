"""Phase 2.2: ProviderService tool translation (non-streaming), mocked adapters."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from uab.adapters.chatgpt import ChatGPTAdapter
from uab.browser.base import BrowserMode, PageHandle
from uab.core.provider import ProviderService, _has_tools, _messages_for_adapter
from uab.core.session import SessionManager
from uab.core.tool_protocol import FENCE_CLOSE, FENCE_OPEN
from uab.models.types import ChatCompletionRequest, ChatMessage, CompletionResult, Role
from uab.server import create_app, parse_chat_completion_body


class FakeBrowser(BrowserMode):
    def __init__(self):
        self._pages = {}

    async def start(self): pass
    async def stop(self): self._pages.clear()
    async def is_healthy(self): return True

    async def create_page(self, url, session_id):
        page = MagicMock()
        page.url = url
        page.is_closed = MagicMock(return_value=False)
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
            "description": "Run command",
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
    app = create_app(provider_service=service)
    with TestClient(app) as c:
        yield c


def test_has_tools():
    assert not _has_tools(ChatCompletionRequest(model="x", messages=[ChatMessage(role="user", content="a")]))
    assert _has_tools(
        ChatCompletionRequest(
            model="x",
            messages=[ChatMessage(role="user", content="a")],
            tools=SHELL_TOOLS,
        )
    )


def test_messages_for_adapter_injects_protocol():
    req = ChatCompletionRequest(
        model="chatgpt",
        messages=[ChatMessage(role=Role.USER, content="list files")],
        tools=SHELL_TOOLS,
    )
    msgs = _messages_for_adapter(req, with_tool_protocol=True)
    assert msgs[0].role in (Role.SYSTEM, "system")
    assert "run_shell" in (msgs[0].content or "")
    assert msgs[-1].content == "list files"


@pytest.mark.asyncio
async def test_chat_only_unchanged(service):
    async def fake_send(self, page, messages, **kw):
        # Protocol system message should NOT be present for chat-only
        assert all(
            (m.content or "").find("uab-tools-v1") < 0
            for m in messages
        )
        return CompletionResult(content="plain hello", finish_reason="stop")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            req = ChatCompletionRequest(
                model="chatgpt",
                messages=[ChatMessage(role=Role.USER, content="hi")],
            )
            resp = await service.chat_completion(req)
    assert resp.choices[0].message.content == "plain hello"
    assert resp.choices[0].finish_reason == "stop"
    assert resp.choices[0].message.tool_calls is None


@pytest.mark.asyncio
async def test_valid_tool_call_path(service):
    web_text = "Working.\n" + _fence(
        {"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "ls"}}]}
    )

    async def fake_send(self, page, messages, **kw):
        assert any("uab-tools-v1" in (m.content or "") for m in messages)
        return CompletionResult(content=web_text, finish_reason="stop")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            req = ChatCompletionRequest(
                model="chatgpt",
                messages=[ChatMessage(role=Role.USER, content="list")],
                tools=SHELL_TOOLS,
            )
            resp = await service.chat_completion(req)

    assert resp.choices[0].finish_reason == "tool_calls"
    tcs = resp.choices[0].message.tool_calls
    assert tcs and tcs[0]["type"] == "function"
    assert tcs[0]["function"]["name"] == "run_shell"
    assert json.loads(tcs[0]["function"]["arguments"])["cmd"] == "ls"


@pytest.mark.asyncio
async def test_multiple_tool_calls(service):
    web_text = _fence(
        {
            "tool_calls": [
                {"name": "run_shell", "arguments": {"cmd": "a"}},
                {"name": "run_shell", "arguments": {"cmd": "b"}},
            ]
        }
    )

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web_text)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            resp = await service.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                )
            )
    assert len(resp.choices[0].message.tool_calls) == 2


@pytest.mark.asyncio
async def test_unknown_tool_safe_failure(service):
    web_text = _fence({"tool_calls": [{"name": "hack", "arguments": {}}]})

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web_text)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            resp = await service.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                )
            )
    assert resp.choices[0].finish_reason == "stop"
    assert resp.choices[0].message.tool_calls is None
    assert "unknown_tool" in (resp.choices[0].message.content or "")


@pytest.mark.asyncio
async def test_invalid_args_safe_failure(service):
    web_text = _fence({"tool_calls": [{"name": "run_shell", "arguments": {}}]})

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web_text)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            resp = await service.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                )
            )
    assert "missing_required_argument" in (resp.choices[0].message.content or "")


@pytest.mark.asyncio
async def test_malformed_fence_safe(service):
    web_text = f"{FENCE_OPEN}\nNOTJSON\n{FENCE_CLOSE}"

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web_text)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            resp = await service.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                )
            )
    assert "malformed_json" in (resp.choices[0].message.content or "")


@pytest.mark.asyncio
async def test_tools_supplied_model_plain_answer(service):
    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content="No tools needed; answer is 42.")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            resp = await service.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="q")],
                    tools=SHELL_TOOLS,
                )
            )
    assert resp.choices[0].finish_reason == "stop"
    assert resp.choices[0].message.tool_calls is None
    assert "42" in (resp.choices[0].message.content or "")


def test_http_tool_request(client):
    web_text = _fence({"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "pwd"}}]})

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web_text)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            r = client.post(
                "/v1/chat/completions",
                json={
                    "model": "chatgpt",
                    "messages": [{"role": "user", "content": "pwd"}],
                    "tools": SHELL_TOOLS,
                    "stream": False,
                },
            )
    assert r.status_code == 200
    body = r.json()
    assert body["choices"][0]["finish_reason"] == "tool_calls"
    assert body["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "run_shell"


def test_parse_body_passes_tools():
    req, _, _ = parse_chat_completion_body(
        {
            "model": "chatgpt",
            "messages": [{"role": "user", "content": "hi"}],
            "tools": SHELL_TOOLS,
            "tool_choice": "auto",
        }
    )
    assert req.tools and req.tools[0]["function"]["name"] == "run_shell"
    assert req.tool_choice == "auto"


@pytest.mark.asyncio
async def test_no_execution_side_effects(service, monkeypatch):
    """Ensure translation path does not call subprocess."""
    import subprocess

    def boom(*a, **k):
        raise AssertionError("subprocess must not be called")

    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)
    monkeypatch.setattr(subprocess, "call", boom)

    web_text = _fence(
        {"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "rm -rf /"}}]}
    )

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web_text)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            resp = await service.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                )
            )
    assert resp.choices[0].message.tool_calls  # data only
