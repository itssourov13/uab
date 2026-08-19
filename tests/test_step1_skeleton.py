"""Step 1 validation: skeleton, interfaces, registry, imports."""

from __future__ import annotations

import pytest

from uab import __version__
from uab.adapters.base import ProviderAdapter
from uab.adapters.chatgpt import ChatGPTAdapter
from uab.adapters.gemini import GeminiAdapter
from uab.adapters.grok import GrokAdapter
from uab.adapters.registry import AdapterRegistry, registry
from uab.browser.base import BrowserMode, PageHandle
from uab.browser.managed import ManagedBrowserMode
from uab.browser.existing import ExistingBrowserMode
from uab.models.types import (
    ChatCompletionRequest,
    ChatMessage,
    CompletionResult,
    Role,
    SessionInfo,
    SessionStatus,
)


def test_version():
    assert __version__ == "0.1.0"


def test_page_handle():
    h = PageHandle(session_id="s1", raw={"dummy": True})
    assert h.session_id == "s1"
    assert h.raw == {"dummy": True}


def test_browser_mode_is_abstract():
    assert issubclass(ManagedBrowserMode, BrowserMode)
    assert issubclass(ExistingBrowserMode, BrowserMode)
    # Phase 4.2: ExistingBrowserMode is constructible (CDP connect on start)
    mode = ExistingBrowserMode(cdp_url="http://127.0.0.1:9222")
    assert mode.cdp_url.startswith("http")


@pytest.mark.asyncio
async def test_managed_browser_mode_skeleton():
    m = ManagedBrowserMode(user_data_dir="/tmp/uab-test", headless=True)
    assert m.user_data_dir.endswith("uab-test") or "uab-test" in m.user_data_dir
    assert m.headless is True
    # After Step 2, start() is implemented; just check the object is constructible
    assert m._started is False


def test_provider_adapter_is_abstract():
    assert issubclass(ChatGPTAdapter, ProviderAdapter)
    assert issubclass(GeminiAdapter, ProviderAdapter)
    assert issubclass(GrokAdapter, ProviderAdapter)


def test_chatgpt_adapter_metadata():
    a = ChatGPTAdapter()
    assert a.name == "chatgpt"
    assert "chatgpt" in a.supported_models
    assert "chatgpt-4o" in a.supported_models


def test_gemini_adapter_metadata():
    a = GeminiAdapter()
    assert a.name == "gemini"
    assert "gemini-2.5-pro" in a.supported_models


def test_grok_adapter_metadata():
    a = GrokAdapter()
    assert a.name == "grok"
    assert "grok-3" in a.supported_models


def test_adapter_registry():
    reg = AdapterRegistry()
    assert sorted(reg.list_providers()) == ["chatgpt", "gemini", "grok"]

    assert reg.get_by_provider("chatgpt") is not None
    assert reg.get_by_provider("gemini") is not None
    assert reg.get_by_provider("grok") is not None
    assert reg.get_by_provider("unknown") is None

    assert reg.get_by_model("chatgpt-4o").name == "chatgpt"
    assert reg.get_by_model("gemini-2.5-pro").name == "gemini"
    assert reg.get_by_model("grok-3").name == "grok"
    assert reg.get_by_model("chatgpt").name == "chatgpt"


def test_global_registry():
    assert "chatgpt" in registry.list_providers()
    assert len(registry.list_models()) >= 10


def test_types_roundtrip():
    msg = ChatMessage(role=Role.USER, content="hello")
    assert msg.role == Role.USER
    assert msg.content == "hello"

    req = ChatCompletionRequest(
        model="chatgpt-4o",
        messages=[msg],
        stream=False,
    )
    assert req.model == "chatgpt-4o"
    assert len(req.messages) == 1

    result = CompletionResult(content="hi there")
    assert result.content == "hi there"
    assert result.finish_reason == "stop"

    info = SessionInfo(id="s1", provider="chatgpt")
    assert info.status == SessionStatus.ACTIVE
