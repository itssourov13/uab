"""Phase 3.3: error contract, retry classification, bounded parse retry."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from uab.adapters.chatgpt import ChatGPTAdapter
from uab.browser.base import BrowserMode, PageHandle
from uab.core.error_contract import (
    INVALID_REQUEST,
    NOT_LOGGED_IN,
    RATE_LIMITED,
    TIMEOUT,
    TOOL_PARSE_ERROR,
    UNKNOWN_TOOL,
    build_error_body,
    canonicalize_code,
    http_status_for,
    is_retryable,
    retry_class,
)
from uab.core.errors import GatewayError
from uab.core.provider import ProviderService
from uab.core.retry_policy import should_parse_retry
from uab.core.session import SessionManager
from uab.core.tool_protocol import FENCE_CLOSE, FENCE_OPEN
from uab.models.types import ChatCompletionRequest, ChatMessage, CompletionResult, Role


def test_canonicalize_aliases():
    assert canonicalize_code("malformed_json") == TOOL_PARSE_ERROR
    assert canonicalize_code("unknown_tool") == UNKNOWN_TOOL


def test_retry_classes():
    assert is_retryable(TIMEOUT) is True
    assert is_retryable(RATE_LIMITED) is True
    assert is_retryable(INVALID_REQUEST) is False
    assert retry_class(TOOL_PARSE_ERROR) == "conditional"
    assert retry_class(UNKNOWN_TOOL) is False
    assert is_retryable(NOT_LOGGED_IN) is False


def test_http_mapping():
    assert http_status_for(INVALID_REQUEST) == 400
    assert http_status_for(NOT_LOGGED_IN) == 401
    assert http_status_for(RATE_LIMITED) == 429
    assert http_status_for(TIMEOUT) == 504


def test_error_body_shape():
    body = build_error_body(RATE_LIMITED, "slow down", retry_after=5.0, provider="chatgpt")
    err = body["error"]
    assert err["code"] == RATE_LIMITED
    assert err["type"] == "gateway_error"
    assert err["retryable"] is True
    assert err["retry_after"] == 5.0
    assert err["provider"] == "chatgpt"


def test_gateway_error_envelope():
    e = GatewayError(TIMEOUT, "took too long", provider="grok")
    body = e.to_openai_error_body()
    assert body["error"]["code"] == TIMEOUT
    assert body["error"]["retryable"] is True
    assert e.http_status == 504


def test_sanitize_secrets():
    e = GatewayError(INVALID_REQUEST, "Authorization: Bearer SECRET123")
    assert "SECRET123" not in e.message


def test_should_parse_retry_once():
    d1 = should_parse_retry(TOOL_PARSE_ERROR, already_retried=False)
    assert d1.should_retry is True
    d2 = should_parse_retry(TOOL_PARSE_ERROR, already_retried=True)
    assert d2.should_retry is False
    d3 = should_parse_retry(UNKNOWN_TOOL, already_retried=False)
    assert d3.should_retry is False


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


@pytest.mark.asyncio
async def test_parse_retry_at_most_once():
    svc = ProviderService(SessionManager(browser=FakeBrowser()))
    calls = {"n": 0}

    async def fake_send(self, page, messages, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            return CompletionResult(content=f"{FENCE_OPEN}\nNOTJSON\n{FENCE_CLOSE}")
        # Second attempt still bad — must not call a third time
        return CompletionResult(content=f"{FENCE_OPEN}\nSTILLBAD\n{FENCE_CLOSE}")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            resp = await svc.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                    tool_choice="required",
                )
            )
    assert calls["n"] == 2  # original + one retry
    # Final failure surfaces as assistant note, not crash
    assert resp.choices[0].finish_reason == "stop"


@pytest.mark.asyncio
async def test_parse_retry_succeeds_second_time():
    svc = ProviderService(SessionManager(browser=FakeBrowser()))
    calls = {"n": 0}
    good = (
        f"{FENCE_OPEN}\n"
        + json.dumps({"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "ls"}}]})
        + f"\n{FENCE_CLOSE}"
    )

    async def fake_send(self, page, messages, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            return CompletionResult(content=f"{FENCE_OPEN}\n{{bad\n{FENCE_CLOSE}")
        return CompletionResult(content=good)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            resp = await svc.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                )
            )
    assert calls["n"] == 2
    assert resp.choices[0].finish_reason == "tool_calls"


@pytest.mark.asyncio
async def test_no_subprocess_on_retry(monkeypatch):
    import subprocess

    def boom(*a, **k):
        raise AssertionError("no exec")

    monkeypatch.setattr(subprocess, "run", boom)
    svc = ProviderService(SessionManager(browser=FakeBrowser()))

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=f"{FENCE_OPEN}\nNOTJSON\n{FENCE_CLOSE}")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            await svc.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                )
            )


@pytest.mark.asyncio
async def test_chat_only_no_parse_retry():
    svc = ProviderService(SessionManager(browser=FakeBrowser()))
    calls = {"n": 0}

    async def fake_send(self, page, messages, **kw):
        calls["n"] += 1
        return CompletionResult(content="hello")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            await svc.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                )
            )
    assert calls["n"] == 1
