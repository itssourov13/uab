"""ExistingBrowserMode — attach to an already-running browser via CDP (Phase 4.2).

Opt-in only. Default remains ManagedBrowserMode.
Uses Playwright connect_over_cdp. Does not launch a new user profile.
"""

from __future__ import annotations

from typing import Any, Optional

from uab.browser.base import BrowserMode, PageHandle
from uab.core.logging import get_logger

logger = get_logger("browser.existing")


class ExistingBrowserMode(BrowserMode):
    """Connect to a running Chromium/Chrome instance via CDP endpoint."""

    def __init__(
        self,
        cdp_url: str = "http://127.0.0.1:9222",
        *,
        default_timeout_ms: int = 30_000,
    ):
        if not cdp_url or not str(cdp_url).strip():
            raise ValueError("cdp_url is required for ExistingBrowserMode")
        self.cdp_url = str(cdp_url).strip()
        self.default_timeout_ms = default_timeout_ms
        self._playwright: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._pages: dict[str, Any] = {}
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise RuntimeError("playwright is required for ExistingBrowserMode") from exc

        logger.info("Connecting ExistingBrowserMode over CDP: %s", self.cdp_url)
        self._playwright = await async_playwright().start()
        try:
            self._browser = await self._playwright.chromium.connect_over_cdp(self.cdp_url)
        except Exception as exc:
            await self._playwright.stop()
            self._playwright = None
            raise RuntimeError(
                f"Failed to connect over CDP at {self.cdp_url}: {exc}. "
                "Start Chrome with --remote-debugging-port=9222 (or matching port)."
            ) from exc

        # Prefer existing default context
        contexts = self._browser.contexts
        if contexts:
            self._context = contexts[0]
        else:
            self._context = await self._browser.new_context()
        self._started = True
        logger.info("ExistingBrowserMode connected")

    async def stop(self) -> None:
        # Do not close the user's real browser — only disconnect
        self._pages.clear()
        self._context = None
        if self._browser is not None:
            try:
                await self._browser.close()
            except Exception as exc:
                logger.debug("CDP disconnect: %s", exc)
            self._browser = None
        if self._playwright is not None:
            try:
                await self._playwright.stop()
            except Exception:
                pass
            self._playwright = None
        self._started = False
        logger.info("ExistingBrowserMode disconnected")

    async def is_healthy(self) -> bool:
        if not self._started or self._browser is None:
            return False
        try:
            return self._browser.is_connected()
        except Exception:
            return False

    async def create_page(self, url: str, session_id: str) -> PageHandle:
        if not self._started or self._context is None:
            raise RuntimeError("ExistingBrowserMode not started")
        if session_id in self._pages:
            page = self._pages[session_id]
            if not page.is_closed():
                if url and page.url != url:
                    await page.goto(url, wait_until="domcontentloaded")
                return PageHandle(session_id=session_id, raw=page)
        page = await self._context.new_page()
        page.set_default_timeout(self.default_timeout_ms)
        if url:
            await page.goto(url, wait_until="domcontentloaded")
        self._pages[session_id] = page
        return PageHandle(session_id=session_id, raw=page)

    async def get_page(self, session_id: str) -> Optional[PageHandle]:
        page = self._pages.get(session_id)
        if page is None:
            return None
        if page.is_closed():
            self._pages.pop(session_id, None)
            return None
        return PageHandle(session_id=session_id, raw=page)

    async def close_page(self, session_id: str) -> None:
        page = self._pages.pop(session_id, None)
        if page is not None and not page.is_closed():
            try:
                await page.close()
            except Exception as exc:
                logger.debug("close_page: %s", exc)

    async def list_pages(self) -> list[str]:
        dead = [sid for sid, p in self._pages.items() if p.is_closed()]
        for sid in dead:
            self._pages.pop(sid, None)
        return list(self._pages.keys())
