"""Step 2 validation: ManagedBrowserMode with Playwright persistent context."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

import pytest

from uab.browser.base import BrowserMode, PageHandle
from uab.browser.managed import ManagedBrowserMode


@pytest.fixture
def user_data_dir(tmp_path: Path) -> str:
    d = tmp_path / "uab-browser-data"
    d.mkdir()
    return str(d)


@pytest.fixture
async def browser(user_data_dir: str):
    """Start a ManagedBrowserMode instance and stop it after the test."""
    mode = ManagedBrowserMode(
        user_data_dir=user_data_dir,
        headless=True,
        slow_mo=0,
    )
    await mode.start()
    yield mode
    await mode.stop()


@pytest.mark.asyncio
async def test_implements_browser_mode_interface():
    assert issubclass(ManagedBrowserMode, BrowserMode)


@pytest.mark.asyncio
async def test_start_stop(user_data_dir: str):
    mode = ManagedBrowserMode(user_data_dir=user_data_dir, headless=True)
    assert await mode.is_healthy() is False

    await mode.start()
    assert await mode.is_healthy() is True
    assert mode._started is True

    # Idempotent start
    await mode.start()
    assert await mode.is_healthy() is True

    await mode.stop()
    assert await mode.is_healthy() is False
    assert mode._started is False

    # Idempotent stop
    await mode.stop()


@pytest.mark.asyncio
async def test_create_and_get_page(browser: ManagedBrowserMode):
    handle = await browser.create_page("https://example.com", "sess-1")
    assert isinstance(handle, PageHandle)
    assert handle.session_id == "sess-1"
    assert handle.raw is not None

    # Page should be navigated
    page = handle.raw
    assert "example.com" in page.url

    # get_page returns the same logical page
    got = await browser.get_page("sess-1")
    assert got is not None
    assert got.session_id == "sess-1"
    assert got.raw is page

    # Unknown session
    assert await browser.get_page("does-not-exist") is None


@pytest.mark.asyncio
async def test_list_and_close_page(browser: ManagedBrowserMode):
    await browser.create_page("https://example.com", "a")
    await browser.create_page("https://example.com", "b")

    pages = await browser.list_pages()
    assert set(pages) >= {"a", "b"}

    await browser.close_page("a")
    pages = await browser.list_pages()
    assert "a" not in pages
    assert "b" in pages

    # Closing unknown is a no-op
    await browser.close_page("nonexistent")


@pytest.mark.asyncio
async def test_reuse_existing_session_page(browser: ManagedBrowserMode):
    h1 = await browser.create_page("https://example.com", "reuse-me")
    h2 = await browser.create_page("https://example.com", "reuse-me")
    assert h1.raw is h2.raw


@pytest.mark.asyncio
async def test_persistent_user_data_dir_created(user_data_dir: str):
    mode = ManagedBrowserMode(user_data_dir=user_data_dir, headless=True)
    await mode.start()
    assert Path(user_data_dir).is_dir()
    # Playwright writes various files into the profile
    assert any(Path(user_data_dir).iterdir())
    await mode.stop()


@pytest.mark.asyncio
async def test_page_handle_raw_is_playwright_page(browser: ManagedBrowserMode):
    handle = await browser.create_page("https://example.com", "raw-check")
    page = handle.raw
    # Basic Playwright Page API must be available
    title = await page.title()
    assert isinstance(title, str)
    content = await page.content()
    assert "Example Domain" in content or "example" in content.lower()


@pytest.mark.asyncio
async def test_multiple_pages_independent(browser: ManagedBrowserMode):
    h1 = await browser.create_page("https://example.com", "p1")
    h2 = await browser.create_page("https://example.org", "p2")
    assert h1.raw is not h2.raw
    assert "example.com" in h1.raw.url
    assert "example.org" in h2.raw.url


@pytest.mark.asyncio
async def test_stop_closes_everything(user_data_dir: str):
    mode = ManagedBrowserMode(user_data_dir=user_data_dir, headless=True)
    await mode.start()
    await mode.create_page("https://example.com", "x")
    await mode.create_page("https://example.com", "y")
    assert len(await mode.list_pages()) >= 2

    await mode.stop()
    assert await mode.is_healthy() is False
    assert await mode.list_pages() == []
