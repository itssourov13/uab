"""Phase 2.7: adapter turn hardening (mocked) — stale/empty/timeout/login."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from uab.adapters.chatgpt import ChatGPTAdapter
from uab.adapters.gemini import GeminiAdapter
from uab.adapters.grok import GrokAdapter
from uab.adapters.turn import classify_empty_or_stale, wait_for_condition, wait_for_text_change
from uab.browser.base import PageHandle
from uab.models.types import ChatMessage, Role


@pytest.mark.asyncio
async def test_wait_for_condition_success():
    state = {"n": 0}

    async def pred():
        state["n"] += 1
        return state["n"] >= 2

    assert await wait_for_condition(pred, timeout=2.0, poll_interval=0.01) is True


@pytest.mark.asyncio
async def test_wait_for_text_change():
    texts = ["old", "old", "new answer"]
    i = {"n": 0}

    async def get():
        v = texts[min(i["n"], len(texts) - 1)]
        i["n"] += 1
        return v

    result = await wait_for_text_change(get, "old", timeout=2.0, poll_interval=0.01)
    assert result == "new answer"


def test_classify_empty():
    err = classify_empty_or_stale("", "prev")
    assert err and err.code == "empty_response"


def test_classify_stale():
    err = classify_empty_or_stale("same", "same")
    assert err and err.code == "stale_response"


def test_classify_ok():
    assert classify_empty_or_stale("fresh answer", "old") is None


def _mock_page_for_send(*, assistant_sequence: list[str], input_ok: bool = True):
    """Build a page mock that advances assistant text across polls."""
    page = MagicMock()
    page.url = "https://chatgpt.com"
    state = {"i": 0}

    def locator_side_effect(selector: str):
        loc = MagicMock()
        loc.first = loc
        loc.nth = MagicMock(return_value=loc)
        is_input = any(x in selector for x in ["prompt", "textarea", "contenteditable", "Ask", "grokInput"])
        is_assistant = any(
            x in selector
            for x in ["assistant", "markdown", "response", "agent-turn", "grok-response"]
        )
        is_stop = "Stop" in selector or "stop" in selector
        is_send = "send" in selector.lower() or "Send" in selector
        if is_input or is_send:
            loc.count = AsyncMock(return_value=1 if input_ok else 0)
            loc.is_visible = AsyncMock(return_value=input_ok)
            loc.click = AsyncMock()
            loc.fill = AsyncMock()
        elif is_stop:
            loc.count = AsyncMock(return_value=0)
            loc.is_visible = AsyncMock(return_value=False)
        elif is_assistant:
            idx = min(state["i"], len(assistant_sequence) - 1)
            text = assistant_sequence[idx]
            state["i"] += 1
            loc.count = AsyncMock(return_value=1 if text else 0)
            loc.inner_text = AsyncMock(return_value=text)
            loc.is_visible = AsyncMock(return_value=bool(text))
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



@pytest.mark.asyncio
async def test_chatgpt_stale_raises():
    adapter = ChatGPTAdapter(response_timeout=2.0, poll_interval=0.01)
    page = MagicMock()
    handle = PageHandle("s", page)

    async def always_same(raw=None):
        return "old reply"

    with patch.object(adapter, "_get_last_assistant_text", side_effect=always_same):
        with patch.object(adapter, "extract_latest_response", new=AsyncMock(return_value="old reply")):
            with patch.object(adapter, "_ensure_ready", new=AsyncMock()):
                with patch.object(adapter, "_type_and_send", new=AsyncMock()):
                    with patch.object(adapter, "_wait_for_generation_complete", new=AsyncMock()):
                        with pytest.raises(RuntimeError, match="stale_response"):
                            await adapter.send_message(
                                handle,
                                [ChatMessage(role=Role.USER, content="hi")],
                            )


@pytest.mark.asyncio
async def test_chatgpt_empty_raises():
    adapter = ChatGPTAdapter(response_timeout=2.0, poll_interval=0.01)
    page = MagicMock()
    handle = PageHandle("s", page)

    async def empty(raw=None):
        return ""

    with patch.object(adapter, "_get_last_assistant_text", side_effect=empty):
        with patch.object(adapter, "extract_latest_response", new=AsyncMock(return_value="")):
            with patch.object(adapter, "_ensure_ready", new=AsyncMock()):
                with patch.object(adapter, "_type_and_send", new=AsyncMock()):
                    with patch.object(adapter, "_wait_for_generation_complete", new=AsyncMock()):
                        with pytest.raises(RuntimeError, match="empty_response"):
                            await adapter.send_message(
                                handle,
                                [ChatMessage(role=Role.USER, content="hi")],
                            )




@pytest.mark.asyncio
async def test_login_required_chatgpt():
    adapter = ChatGPTAdapter()
    page = MagicMock()
    page.url = "https://chatgpt.com"

    def locator_side_effect(selector: str):
        loc = MagicMock()
        loc.first = loc
        is_login = "Log in" in selector or "Sign up" in selector or "login" in selector
        loc.count = AsyncMock(return_value=1 if is_login else 0)
        loc.is_visible = AsyncMock(return_value=bool(is_login))
        loc.inner_text = AsyncMock(return_value="")
        return loc

    page.locator = MagicMock(side_effect=locator_side_effect)
    err = await adapter.detect_errors(PageHandle("s", page))
    assert err and err.code == "not_logged_in"


def test_no_subprocess_in_turn_module():
    import uab.adapters.turn as turn
    assert not hasattr(turn, "subprocess")

@pytest.mark.asyncio
async def test_chatgpt_successful_turn():
    adapter = ChatGPTAdapter(response_timeout=5.0, poll_interval=0.01)
    handle = PageHandle("s", MagicMock())
    calls = {"n": 0}
    async def get_text(raw=None):
        calls["n"] += 1
        if calls["n"] <= 1:
            return ""
        return "Hello from ChatGPT"
    with patch.object(adapter, "_get_last_assistant_text", side_effect=get_text):
        with patch.object(adapter, "_ensure_ready", new=AsyncMock()):
            with patch.object(adapter, "_type_and_send", new=AsyncMock()):
                with patch.object(adapter, "_wait_for_generation_complete", new=AsyncMock()):
                    result = await adapter.send_message(
                        handle,
                        [ChatMessage(role=Role.USER, content="hi")],
                    )
    assert "Hello" in result.content

@pytest.mark.asyncio
async def test_gemini_successful_turn():
    adapter = GeminiAdapter(response_timeout=5.0, poll_interval=0.01)
    handle = PageHandle("s", MagicMock())
    calls = {"n": 0}
    async def get_text(raw=None):
        calls["n"] += 1
        if calls["n"] <= 1:
            return ""
        return "Gemini says hi"
    with patch.object(adapter, "_get_last_assistant_text", side_effect=get_text):
        with patch.object(adapter, "_ensure_ready", new=AsyncMock()):
            with patch.object(adapter, "_type_and_send", new=AsyncMock()):
                with patch.object(adapter, "_wait_for_generation_complete", new=AsyncMock()):
                    result = await adapter.send_message(
                        handle,
                        [ChatMessage(role=Role.USER, content="hi")],
                    )
    assert "Gemini" in result.content

@pytest.mark.asyncio
async def test_grok_successful_turn():
    adapter = GrokAdapter(response_timeout=5.0, poll_interval=0.01)
    handle = PageHandle("s", MagicMock())
    calls = {"n": 0}
    async def get_text(raw=None):
        calls["n"] += 1
        if calls["n"] <= 1:
            return ""
        return "Grok online"
    with patch.object(adapter, "_get_last_assistant_text", side_effect=get_text):
        with patch.object(adapter, "_ensure_ready", new=AsyncMock()):
            with patch.object(adapter, "_type_and_send", new=AsyncMock()):
                with patch.object(adapter, "_wait_for_generation_complete", new=AsyncMock()):
                    result = await adapter.send_message(
                        handle,
                        [ChatMessage(role=Role.USER, content="hi")],
                    )
    assert "Grok" in result.content
