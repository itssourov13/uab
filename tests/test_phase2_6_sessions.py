"""Phase 2.6: session isolation and client-history authority."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from uab.adapters.chatgpt import ChatGPTAdapter
from uab.browser.base import BrowserMode, PageHandle
from uab.core.errors import GatewayError
from uab.core.provider import ProviderService
from uab.core.session import SessionManager
from uab.core.session_ids import default_session_key, validate_session_id
from uab.models.types import ChatCompletionRequest, ChatMessage, CompletionResult, Role
from uab.server import create_app, parse_chat_completion_body


class FakeBrowser(BrowserMode):
    def __init__(self):
        self._pages = {}
        self.create_count = 0

    async def start(self): pass
    async def stop(self): self._pages.clear()
    async def is_healthy(self): return True

    async def create_page(self, url, session_id):
        self.create_count += 1
        page = MagicMock(url=url, is_closed=MagicMock(return_value=False))
        self._pages[session_id] = page
        return PageHandle(session_id=session_id, raw=page)

    async def get_page(self, session_id):
        p = self._pages.get(session_id)
        return PageHandle(session_id=session_id, raw=p) if p else None

    async def close_page(self, session_id):
        self._pages.pop(session_id, None)

    async def list_pages(self):
        return list(self._pages.keys())


@pytest.fixture
def browser():
    return FakeBrowser()


@pytest.fixture
def sm(browser):
    return SessionManager(browser=browser)


def test_validate_session_id_ok():
    assert validate_session_id("abc-123") == "abc-123"
    assert validate_session_id(None) is None


def test_validate_session_id_path_rejected():
    with pytest.raises(GatewayError):
        validate_session_id("../etc/passwd")
    with pytest.raises(GatewayError):
        validate_session_id("a/b")
    with pytest.raises(GatewayError):
        validate_session_id("x" * 200)


def test_default_session_key_per_provider():
    assert default_session_key("chatgpt") != default_session_key("grok")


@pytest.mark.asyncio
async def test_explicit_session_id(sm, browser):
    s1 = await sm.get_or_create_session(model="chatgpt", session_id="client-A")
    s2 = await sm.get_or_create_session(model="chatgpt", session_id="client-A")
    assert s1.id == s2.id
    assert browser.create_count == 1


@pytest.mark.asyncio
async def test_two_independent_session_ids(sm, browser):
    a = await sm.get_or_create_session(model="chatgpt", session_id="sess-A")
    b = await sm.get_or_create_session(model="chatgpt", session_id="sess-B")
    assert a.id != b.id
    assert a.page_id != b.page_id
    assert browser.create_count == 2


@pytest.mark.asyncio
async def test_omitted_session_id_reuses_provider_default(sm, browser):
    a = await sm.get_or_create_session(model="chatgpt")
    b = await sm.get_or_create_session(model="chatgpt")
    assert a.id == b.id
    assert browser.create_count == 1


@pytest.mark.asyncio
async def test_force_new_session(sm, browser):
    a = await sm.get_or_create_session(model="chatgpt", session_id="fixed")
    b = await sm.get_or_create_session(model="chatgpt", session_id="fixed", force_new=True)
    assert a.page_id != b.page_id
    assert a.id == b.id == "fixed"
    assert browser.create_count == 2


@pytest.mark.asyncio
async def test_unknown_session_id_creates(sm, browser):
    s = await sm.get_or_create_session(model="chatgpt", session_id="brand-new-id")
    assert s.client_session_id == "brand-new-id"
    assert browser.create_count == 1


@pytest.mark.asyncio
async def test_no_cross_session_leak(sm, browser):
    a = await sm.get_or_create_session(model="chatgpt", session_id="iso-1")
    b = await sm.get_or_create_session(model="chatgpt", session_id="iso-2")
    assert a.page.session_id != b.page.session_id


@pytest.mark.asyncio
async def test_history_authority_in_provider(sm):
    """Client messages are what the adapter receives (plus protocol), not a hidden server store."""
    svc = ProviderService(sm)
    seen = {}

    async def fake_send(self, page, messages, **kw):
        seen["messages"] = [(str(m.role), m.content) for m in messages]
        return CompletionResult(content="ok")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            await svc.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[
                        ChatMessage(role=Role.USER, content="turn1"),
                        ChatMessage(role=Role.ASSISTANT, content="reply1"),
                        ChatMessage(role=Role.USER, content="turn2"),
                    ],
                ),
                session_id="hist-1",
            )
    contents = [c for _, c in seen["messages"]]
    assert any("turn1" in (c or "") for c in contents)
    assert any("turn2" in (c or "") for c in contents)


@pytest.mark.asyncio
async def test_tool_history_round_trip_same_session(sm):
    svc = ProviderService(sm)
    seen = {}

    async def fake_send(self, page, messages, **kw):
        seen["blob"] = "\n".join(m.content or "" for m in messages)
        return CompletionResult(content="next")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            await svc.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[
                        ChatMessage(role=Role.USER, content="go"),
                        ChatMessage(
                            role=Role.ASSISTANT,
                            tool_calls=[
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "run_shell",
                                        "arguments": "{\"cmd\":\"ls\"}",
                                    },
                                }
                            ],
                        ),
                        ChatMessage(role=Role.TOOL, content="file.txt", tool_call_id="call_1"),
                    ],
                    tools=[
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
                    ],
                ),
                session_id="tools-hist",
            )
    assert "file.txt" in seen["blob"]
    assert "UAB_TOOL_RESULT" in seen["blob"] or "tool" in seen["blob"].lower()


def test_http_malformed_session_id():
    sm = SessionManager(browser=FakeBrowser())
    app = create_app(ProviderService(sm))
    with TestClient(app) as c:
        r = c.post(
            "/v1/chat/completions",
            json={
                "model": "chatgpt",
                "messages": [{"role": "user", "content": "hi"}],
                "session_id": "../evil",
            },
        )
    assert r.status_code == 400


def test_parse_rejects_bad_session_id():
    with pytest.raises(GatewayError):
        parse_chat_completion_body(
            {
                "model": "chatgpt",
                "messages": [{"role": "user", "content": "hi"}],
                "session_id": "a/b",
            }
        )
