"""Phase 4.2: ExistingBrowserMode (CDP) — unit tests with mocks."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from uab.browser.existing import ExistingBrowserMode


def test_requires_cdp_url():
    with pytest.raises(ValueError):
        ExistingBrowserMode(cdp_url="")


@pytest.mark.asyncio
async def test_start_connects_over_cdp():
    mode = ExistingBrowserMode(cdp_url="http://127.0.0.1:9222")

    mock_page = MagicMock()
    mock_page.is_closed = MagicMock(return_value=False)
    mock_page.goto = AsyncMock()
    mock_page.set_default_timeout = MagicMock()
    mock_page.url = "about:blank"

    mock_context = MagicMock()
    mock_context.new_page = AsyncMock(return_value=mock_page)

    mock_browser = MagicMock()
    mock_browser.contexts = [mock_context]
    mock_browser.is_connected = MagicMock(return_value=True)
    mock_browser.close = AsyncMock()

    mock_pw = MagicMock()
    mock_pw.chromium.connect_over_cdp = AsyncMock(return_value=mock_browser)
    mock_pw.stop = AsyncMock()

    class _AP:
        async def start(self):
            return mock_pw

    with patch("playwright.async_api.async_playwright", return_value=_AP()):
        await mode.start()
        assert await mode.is_healthy() is True
        handle = await mode.create_page("https://example.com", "s1")
        assert handle.session_id == "s1"
        assert "s1" in await mode.list_pages()
        await mode.close_page("s1")
        await mode.stop()
        assert mode._started is False


@pytest.mark.asyncio
async def test_stop_does_not_require_started():
    mode = ExistingBrowserMode(cdp_url="http://127.0.0.1:9222")
    await mode.stop()  # no-op safe


def test_managed_still_importable():
    from uab.browser.managed import ManagedBrowserMode
    assert ManagedBrowserMode is not None
