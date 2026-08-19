"""ManagedBrowserMode – Playwright persistent context (MVP implementation).

Uses launch_persistent_context so login cookies and local storage survive
across restarts. All interaction goes through the BrowserMode interface;
adapters never import Playwright.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

from playwright.async_api import BrowserContext, Page, async_playwright
from playwright.async_api import Playwright as AsyncPlaywright

from uab.browser.base import BrowserMode, PageHandle
from uab.core.logging import get_logger

logger = get_logger("browser.managed")


class ManagedBrowserMode(BrowserMode):
    """Playwright-based managed browser with persistent user data directory."""

    def __init__(
        self,
        user_data_dir: str,
        headless: bool = False,
        slow_mo: int = 0,
        viewport: Optional[dict] = None,
    ):
        self.user_data_dir = str(Path(user_data_dir).expanduser().resolve())
        self.headless = headless
        self.slow_mo = slow_mo
        self.viewport = viewport or {"width": 1280, "height": 900}

        self._playwright: Optional[AsyncPlaywright] = None
        self._context: Optional[BrowserContext] = None
        self._pages: dict[str, Page] = {}  # session_id → Page
        self._started = False
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        """Launch (or re-attach to) a persistent Chromium context."""
        async with self._lock:
            if self._started:
                logger.debug("ManagedBrowserMode already started")
                return

            Path(self.user_data_dir).mkdir(parents=True, exist_ok=True)
            logger.info(
                "Starting ManagedBrowserMode (user_data_dir=%s, headless=%s)",
                self.user_data_dir,
                self.headless,
            )

            self._playwright = await async_playwright().start()
            self._context = await self._playwright.chromium.launch_persistent_context(
                user_data_dir=self.user_data_dir,
                headless=self.headless,
                slow_mo=self.slow_mo,
                viewport=self.viewport,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-first-run",
                    "--no-default-browser-check",
                ],
                ignore_default_args=["--enable-automation"],
            )

            # Track any pages that were restored from the persistent context
            for page in self._context.pages:
                # Assign temporary ids for restored pages; real session_ids
                # are given when create_page / get_page is used by the Session Manager.
                temp_id = f"restored-{id(page)}"
                self._pages[temp_id] = page
                page.on("close", lambda p=page: self._on_page_close(p))

            self._started = True
            logger.info("ManagedBrowserMode started successfully")

    async def stop(self) -> None:
        """Close all pages and the persistent context."""
        async with self._lock:
            if not self._started:
                return

            logger.info("Stopping ManagedBrowserMode")
            # Close pages we know about
            for session_id, page in list(self._pages.items()):
                try:
                    if not page.is_closed():
                        await page.close()
                except Exception as exc:
                    logger.warning("Error closing page %s: %s", session_id, exc)
            self._pages.clear()

            if self._context is not None:
                try:
                    await self._context.close()
                except Exception as exc:
                    logger.warning("Error closing context: %s", exc)
                self._context = None

            if self._playwright is not None:
                try:
                    await self._playwright.stop()
                except Exception as exc:
                    logger.warning("Error stopping Playwright: %s", exc)
                self._playwright = None

            self._started = False
            logger.info("ManagedBrowserMode stopped")

    async def is_healthy(self) -> bool:
        if not self._started or self._context is None:
            return False
        try:
            # A cheap check: context still has a browser
            _ = self._context.browser
            return True
        except Exception:
            return False

    async def create_page(self, url: str, session_id: str) -> PageHandle:
        """Open a new page navigated to *url* and register it under *session_id*."""
        if not self._started or self._context is None:
            raise RuntimeError("ManagedBrowserMode is not started. Call start() first.")

        async with self._lock:
            if session_id in self._pages:
                page = self._pages[session_id]
                if not page.is_closed():
                    logger.debug("Reusing existing page for session %s", session_id)
                    if url and page.url != url:
                        await page.goto(url, wait_until="domcontentloaded")
                    return PageHandle(session_id=session_id, raw=page)
                # stale entry
                del self._pages[session_id]

            logger.info("Creating new page for session %s → %s", session_id, url)
            page = await self._context.new_page()
            page.on("close", lambda p=page: self._on_page_close(p))
            self._pages[session_id] = page

            if url:
                await page.goto(url, wait_until="domcontentloaded")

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
        if page is None:
            return
        try:
            if not page.is_closed():
                await page.close()
            logger.debug("Closed page for session %s", session_id)
        except Exception as exc:
            logger.warning("Error closing page %s: %s", session_id, exc)

    async def list_pages(self) -> list[str]:
        # Prune closed pages
        dead = [sid for sid, p in self._pages.items() if p.is_closed()]
        for sid in dead:
            self._pages.pop(sid, None)
        return list(self._pages.keys())

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _on_page_close(self, page: Page) -> None:
        """Callback when a page is closed by the user or by Playwright."""
        for sid, p in list(self._pages.items()):
            if p is page:
                self._pages.pop(sid, None)
                logger.debug("Page for session %s was closed externally", sid)
                break
