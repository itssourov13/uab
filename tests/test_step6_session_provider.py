"""Step 6 validation: SessionManager + ProviderService wiring."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from uab.adapters.chatgpt import ChatGPTAdapter
from uab.adapters.gemini import GeminiAdapter
from uab.adapters.grok import GrokAdapter
from uab.adapters.registry import AdapterRegistry
from uab.browser.base import BrowserMode, PageHandle
from uab.core.provider import ProviderService
from uab.core.session import Session, SessionManager
from uab.models.types import (
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatMessage,
    CompletionResult,
    Role,
    SessionStatus,
)


class FakeBrowser(BrowserMode):
    """Minimal in-memory BrowserMode for unit tests."""

    def __init__(self):
        self._pages: dict[str, MagicMock] = {}
        self._started = False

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
def browser() -> FakeBrowser:
    return FakeBrowser()


@pytest.fixture
def registry() -> AdapterRegistry:
    return AdapterRegistry()


@pytest.fixture
async def session_manager(browser: FakeBrowser, registry: AdapterRegistry) -> SessionManager:
    await browser.start()
    return SessionManager(browser=browser, adapter_registry=registry, default_provider="chatgpt")


# --------------------------------------------------------------------------
# SessionManager tests
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_create_session_for_chatgpt(session_manager: SessionManager):
    sess = await session_manager.get_or_create_session(model="chatgpt-4o")
    assert sess.provider == "chatgpt"
    assert isinstance(sess.adapter, ChatGPTAdapter)
    assert sess.status == SessionStatus.ACTIVE
    assert sess.id  # public id is storage key (client id or default__provider)


@pytest.mark.asyncio
async def test_create_session_for_gemini(session_manager: SessionManager):
    sess = await session_manager.get_or_create_session(model="gemini-2.5-pro")
    assert sess.provider == "gemini"
    assert isinstance(sess.adapter, GeminiAdapter)


@pytest.mark.asyncio
async def test_create_session_for_grok(session_manager: SessionManager):
    sess = await session_manager.get_or_create_session(model="grok-3")
    assert sess.provider == "grok"
    assert isinstance(sess.adapter, GrokAdapter)


@pytest.mark.asyncio
async def test_reuse_existing_session(session_manager: SessionManager):
    s1 = await session_manager.get_or_create_session(model="chatgpt")
    s2 = await session_manager.get_or_create_session(model="chatgpt-4o")
    assert s1.id == s2.id  # same provider → reuse


@pytest.mark.asyncio
async def test_force_new_session(session_manager: SessionManager):
    s1 = await session_manager.get_or_create_session(model="chatgpt")
    s2 = await session_manager.get_or_create_session(model="chatgpt", force_new=True)
    assert s1.page_id != s2.page_id


@pytest.mark.asyncio
async def test_explicit_session_id(session_manager: SessionManager):
    s1 = await session_manager.get_or_create_session(model="chatgpt", session_id="my-fixed-id")
    assert s1.id == "my-fixed-id"
    s2 = await session_manager.get_or_create_session(model="chatgpt", session_id="my-fixed-id")
    assert s2.id == "my-fixed-id"
    assert s1 is s2 or s1.id == s2.id


@pytest.mark.asyncio
async def test_list_and_close(session_manager: SessionManager):
    await session_manager.get_or_create_session(model="chatgpt")
    await session_manager.get_or_create_session(model="gemini", force_new=True)
    infos = await session_manager.list_sessions()
    assert len(infos) >= 2

    sid = infos[0].id
    await session_manager.close_session(sid)
    remaining = await session_manager.list_sessions()
    assert all(i.id != sid for i in remaining)


@pytest.mark.asyncio
async def test_default_provider_fallback(session_manager: SessionManager):
    # Unknown model falls back to default (chatgpt)
    sess = await session_manager.get_or_create_session(model="totally-unknown-model-xyz")
    assert sess.provider == "chatgpt"


# --------------------------------------------------------------------------
# ProviderService tests (mocked adapter calls)
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_provider_complete(session_manager: SessionManager):
    service = ProviderService(session_manager)

    # Patch the adapter that will be used
    async def fake_send(self, page, messages, **kwargs):
        return CompletionResult(content="Hello from mock", finish_reason="stop")

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            req = ChatCompletionRequest(
                model="chatgpt",
                messages=[ChatMessage(role=Role.USER, content="Hi")],
                stream=False,
            )
            resp = await service.chat_completion(req)
            assert isinstance(resp, ChatCompletionResponse)
            assert resp.choices[0].message.content == "Hello from mock"
            assert resp.model == "chatgpt"


@pytest.mark.asyncio
async def test_provider_stream(session_manager: SessionManager):
    service = ProviderService(session_manager)

    async def fake_stream(self, page, messages, **kwargs):
        yield "Hel"
        yield "lo"

    with patch.object(ChatGPTAdapter, "stream_message", new=fake_stream):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            req = ChatCompletionRequest(
                model="chatgpt",
                messages=[ChatMessage(role=Role.USER, content="Hi")],
                stream=True,
            )
            gen = await service.chat_completion(req)
            chunks = []
            async for c in gen:
                chunks.append(c)
            assert len(chunks) >= 3  # role + 2 deltas + final
            contents = [
                c.choices[0].delta.content
                for c in chunks
                if c.choices[0].delta.content
            ]
            assert "Hel" in contents
            assert "lo" in contents


@pytest.mark.asyncio
async def test_provider_not_logged_in_raises(session_manager: SessionManager):
    service = ProviderService(session_manager)
    from uab.models.types import ErrorInfo

    async def fake_detect(self, page):
        return ErrorInfo(code="not_logged_in", message="Please log in", recoverable=True)

    with patch.object(ChatGPTAdapter, "detect_errors", new=fake_detect):
        req = ChatCompletionRequest(
            model="chatgpt",
            messages=[ChatMessage(role=Role.USER, content="Hi")],
        )
        from uab.core.errors import GatewayError
        with pytest.raises(GatewayError) as ei:
            await service.chat_completion(req)
        assert ei.value.code == "not_logged_in"
