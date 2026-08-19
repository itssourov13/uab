"""Phase 3.6: optional observability (off by default)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from uab.adapters.chatgpt import ChatGPTAdapter
from uab.browser.base import BrowserMode, PageHandle
from uab.core.observability import (
    EVT_COMPLETION_FINISHED,
    EVT_TOOL_CALL_PARSED,
    Observability,
    ObservabilityConfig,
    configure_observability,
    get_observability,
    redact,
)
from uab.core.provider import ProviderService
from uab.core.session import SessionManager
from uab.core.tool_protocol import FENCE_CLOSE, FENCE_OPEN
from uab.models.types import ChatCompletionRequest, ChatMessage, CompletionResult, Role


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


def test_disabled_by_default():
    configure_observability(ObservabilityConfig(enabled=False))
    obs = get_observability()
    assert obs.config.enabled is False
    events = []
    obs.add_hook(lambda e, p: events.append(e))
    obs.emit("request_received", request_id="x")
    assert events == []


def test_enable_and_events():
    configure_observability(ObservabilityConfig(enabled=True, log_tool_names=True))
    obs = get_observability()
    events = []
    obs.add_hook(lambda e, p: events.append((e, p)))
    rid = obs.on_request()
    assert rid.startswith("req_")
    obs.on_success(rid)
    names = [e for e, _ in events]
    assert "request_received" in names
    assert EVT_COMPLETION_FINISHED in names


def test_redact_secrets():
    assert "SECRET" not in redact("Authorization: Bearer SECRET")
    assert "[REDACTED]" in redact("api_key=abc123")


def test_tool_args_not_logged_by_default():
    configure_observability(ObservabilityConfig(enabled=True, log_tool_arguments=False))
    obs = get_observability()
    captured = []
    obs.add_hook(lambda e, p: captured.append(p))
    obs.emit("tool_call_parsed", tool_arguments={"cmd": "secret"}, tool_names=["echo"])
    assert "tool_arguments" not in captured[0]
    assert captured[0].get("tool_names") == ["echo"]


@pytest.mark.asyncio
async def test_provider_emits_when_enabled():
    configure_observability(ObservabilityConfig(enabled=True))
    obs = get_observability()
    events = []
    obs.add_hook(lambda e, p: events.append(e))
    svc = ProviderService(SessionManager(browser=FakeBrowser()))
    svc.obs = obs

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content="hi")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            await svc.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                )
            )
    assert "request_received" in events
    assert "session_selected" in events
    assert EVT_COMPLETION_FINISHED in events
    assert obs.metrics.successful_requests >= 1


@pytest.mark.asyncio
async def test_tool_call_metric():
    configure_observability(ObservabilityConfig(enabled=True, log_tool_names=True))
    obs = get_observability()
    events = []
    obs.add_hook(lambda e, p: events.append(e))
    svc = ProviderService(SessionManager(browser=FakeBrowser()))
    svc.obs = obs
    web = (
        f"{FENCE_OPEN}\n"
        + json.dumps({"tool_calls": [{"name": "echo", "arguments": {"text": "a"}}]})
        + f"\n{FENCE_CLOSE}"
    )

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web)

    tools = [
        {
            "type": "function",
            "function": {
                "name": "echo",
                "parameters": {
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                },
            },
        }
    ]
    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            await svc.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=tools,
                )
            )
    assert EVT_TOOL_CALL_PARSED in events
    assert obs.metrics.tool_call_count >= 1


@pytest.fixture(autouse=True)
def _reset_obs():
    configure_observability(ObservabilityConfig(enabled=False))
    yield
    configure_observability(ObservabilityConfig(enabled=False))
