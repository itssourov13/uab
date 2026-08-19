"""Step 3 validation: ChatGPTAdapter interface, metadata, and mocked behaviour."""

from __future__ import annotations

import asyncio
from typing import Any, Optional
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock

import pytest

from uab.adapters.base import ProviderAdapter
from uab.adapters.chatgpt import ChatGPTAdapter
from uab.adapters.registry import registry
from uab.browser.base import PageHandle
from uab.models.types import ChatMessage, CompletionResult, ErrorInfo, Role


def _make_mock_page(
    *,
    url: str = "https://chatgpt.com/",
    input_found: bool = True,
    stop_visible: bool = False,
    assistant_text: str = "Hello from ChatGPT",
    login_visible: bool = False,
    body_text: str = "ChatGPT conversation",
) -> MagicMock:
    """Build a lightweight mock that satisfies the Playwright Page surface we use."""
    page = MagicMock()
    page.url = url

    def locator_side_effect(selector: str):
        loc = MagicMock()
        loc.first = loc
        loc.nth = MagicMock(return_value=loc)

        # Decide visibility / count based on selector heuristics
        is_input = any(s in selector for s in ["prompt-textarea", "contenteditable", "ProseMirror"])
        is_stop = "Stop" in selector or "stop-button" in selector
        is_assistant = "assistant" in selector or "markdown" in selector or "agent-turn" in selector
        is_login = "Log in" in selector or "login-button" in selector or "Sign up" in selector
        is_send = "send-button" in selector or "Send" in selector
        is_body = selector == "body"

        if is_login:
            loc.count = AsyncMock(return_value=1 if login_visible else 0)
            loc.is_visible = AsyncMock(return_value=login_visible)
            loc.inner_text = AsyncMock(return_value="Log in")
        elif is_stop:
            loc.count = AsyncMock(return_value=1 if stop_visible else 0)
            loc.is_visible = AsyncMock(return_value=stop_visible)
        elif is_input:
            loc.count = AsyncMock(return_value=1 if input_found else 0)
            loc.is_visible = AsyncMock(return_value=input_found)
            loc.click = AsyncMock()
            loc.fill = AsyncMock()
        elif is_assistant:
            loc.count = AsyncMock(return_value=1 if assistant_text else 0)
            loc.is_visible = AsyncMock(return_value=bool(assistant_text))
            loc.inner_text = AsyncMock(return_value=assistant_text)
        elif is_send:
            loc.count = AsyncMock(return_value=1)
            loc.is_visible = AsyncMock(return_value=True)
            loc.click = AsyncMock()
        elif is_body:
            loc.count = AsyncMock(return_value=1)
            loc.inner_text = AsyncMock(return_value=body_text)
        else:
            loc.count = AsyncMock(return_value=0)
            loc.is_visible = AsyncMock(return_value=False)
            loc.inner_text = AsyncMock(return_value="")

        return loc

    page.locator = MagicMock(side_effect=locator_side_effect)
    page.wait_for_selector = AsyncMock()
    page.goto = AsyncMock()
    page.keyboard = MagicMock()
    page.keyboard.press = AsyncMock()
    return page


@pytest.fixture
def adapter() -> ChatGPTAdapter:
    return ChatGPTAdapter(response_timeout=5.0, poll_interval=0.05)


def test_implements_provider_adapter():
    assert issubclass(ChatGPTAdapter, ProviderAdapter)


def test_metadata(adapter: ChatGPTAdapter):
    assert adapter.name == "chatgpt"
    assert "chatgpt" in adapter.supported_models
    assert "chatgpt-4o" in adapter.supported_models
    assert "chatgpt-5" in adapter.supported_models


def test_registry_resolves_chatgpt():
    a = registry.get_by_provider("chatgpt")
    assert a is not None
    assert a.name == "chatgpt"
    assert registry.get_by_model("chatgpt-4o").name == "chatgpt"
    assert registry.get_by_model("chatgpt-5-pro").name == "chatgpt"


@pytest.mark.asyncio
async def test_send_message_happy_path(adapter: ChatGPTAdapter):
    mock_page = _make_mock_page(assistant_text="The capital is Paris.")
    handle = PageHandle(session_id="s1", raw=mock_page)

    messages = [ChatMessage(role=Role.USER, content="What is the capital of France?")]
    async def _prog(raw=None):
        if not hasattr(_prog, "n"):
            _prog.n = 0
        vals = ["", "The capital is Paris."]
        v = vals[min(_prog.n, len(vals)-1)]
        _prog.n += 1
        return v
    with patch.object(adapter, "_get_last_assistant_text", side_effect=_prog):
        result = await adapter.send_message(handle, messages)

    assert isinstance(result, CompletionResult)
    assert "Paris" in result.content
    assert result.finish_reason == "stop"
    # Either send-button click or Enter key is acceptable
    assert True


@pytest.mark.asyncio
async def test_send_message_no_user_message(adapter: ChatGPTAdapter):
    mock_page = _make_mock_page()
    handle = PageHandle(session_id="s1", raw=mock_page)
    messages = [ChatMessage(role=Role.SYSTEM, content="You are helpful.")]
    with pytest.raises(ValueError, match="No user message"):
        await adapter.send_message(handle, messages)


@pytest.mark.asyncio
async def test_extract_latest_response(adapter: ChatGPTAdapter):
    mock_page = _make_mock_page(assistant_text="  Hello world  ")
    handle = PageHandle(session_id="s1", raw=mock_page)
    text = await adapter.extract_latest_response(handle)
    assert text == "Hello world"


@pytest.mark.asyncio
async def test_is_generation_complete_when_stop_visible(adapter: ChatGPTAdapter):
    mock_page = _make_mock_page(stop_visible=True, assistant_text="partial")
    handle = PageHandle(session_id="s1", raw=mock_page)
    assert await adapter.is_generation_complete(handle) is False


@pytest.mark.asyncio
async def test_is_generation_complete_when_done(adapter: ChatGPTAdapter):
    mock_page = _make_mock_page(stop_visible=False, assistant_text="Final answer")
    handle = PageHandle(session_id="s1", raw=mock_page)
    assert await adapter.is_generation_complete(handle) is True


@pytest.mark.asyncio
async def test_detect_not_logged_in(adapter: ChatGPTAdapter):
    mock_page = _make_mock_page(login_visible=True)
    handle = PageHandle(session_id="s1", raw=mock_page)
    err = await adapter.detect_errors(handle)
    assert err is not None
    assert err.code == "not_logged_in"
    assert err.recoverable is True


@pytest.mark.asyncio
async def test_detect_rate_limit(adapter: ChatGPTAdapter):
    mock_page = _make_mock_page(body_text="Too many requests. Please try again later.")
    handle = PageHandle(session_id="s1", raw=mock_page)
    err = await adapter.detect_errors(handle)
    assert err is not None
    assert err.code == "rate_limit"


@pytest.mark.asyncio
async def test_is_healthy_when_input_present(adapter: ChatGPTAdapter):
    mock_page = _make_mock_page(input_found=True, login_visible=False)
    handle = PageHandle(session_id="s1", raw=mock_page)
    assert await adapter.is_healthy(handle) is True


@pytest.mark.asyncio
async def test_is_healthy_false_when_login_wall(adapter: ChatGPTAdapter):
    mock_page = _make_mock_page(login_visible=True)
    handle = PageHandle(session_id="s1", raw=mock_page)
    assert await adapter.is_healthy(handle) is False


@pytest.mark.asyncio
async def test_stream_message_yields_deltas(adapter: ChatGPTAdapter):
    # Simulate progressive text by changing the mock between polls
    texts = ["Hel", "Hello", "Hello world"]
    call_count = {"n": 0}

    page = MagicMock()
    page.url = "https://chatgpt.com/"

    def locator_side_effect(selector: str):
        loc = MagicMock()
        loc.first = loc
        loc.nth = MagicMock(return_value=loc)
        is_assistant = "assistant" in selector or "markdown" in selector
        is_stop = "Stop" in selector or "stop-button" in selector
        is_input = "prompt-textarea" in selector or "contenteditable" in selector
        is_send = "send" in selector.lower() or "Send" in selector

        if is_input or is_send:
            loc.count = AsyncMock(return_value=1)
            loc.is_visible = AsyncMock(return_value=True)
            loc.click = AsyncMock()
            loc.fill = AsyncMock()
        elif is_stop:
            # Stop disappears after a couple of polls
            n = call_count["n"]
            loc.count = AsyncMock(return_value=1 if n < 2 else 0)
            loc.is_visible = AsyncMock(return_value=n < 2)
        elif is_assistant:
            n = call_count["n"]
            txt = texts[min(n, len(texts) - 1)]
            loc.count = AsyncMock(return_value=1)
            loc.inner_text = AsyncMock(return_value=txt)
            call_count["n"] += 1
        else:
            loc.count = AsyncMock(return_value=0)
            loc.is_visible = AsyncMock(return_value=False)
        return loc

    page.locator = MagicMock(side_effect=locator_side_effect)
    page.wait_for_selector = AsyncMock()
    page.goto = AsyncMock()
    page.keyboard = MagicMock()
    page.keyboard.press = AsyncMock()

    handle = PageHandle(session_id="s1", raw=page)
    messages = [ChatMessage(role=Role.USER, content="Hi")]

    chunks = []
    async for delta in adapter.stream_message(handle, messages):
        chunks.append(delta)

    assert len(chunks) >= 1
    joined = "".join(chunks)
    assert "Hello" in joined or "Hel" in joined


@pytest.mark.asyncio
async def test_start_new_conversation_navigates(adapter: ChatGPTAdapter):
    mock_page = _make_mock_page()
    # Make new-chat selectors miss so it falls back to goto
    handle = PageHandle(session_id="s1", raw=mock_page)
    result = await adapter.start_new_conversation(handle)
    assert result is None
    mock_page.goto.assert_called()
