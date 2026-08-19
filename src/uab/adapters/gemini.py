"""GeminiAdapter – first-class provider for gemini.google.com.

Implements the full ProviderAdapter interface with fallback selector chains.
Adapters only receive PageHandle; they do not import Playwright at module level.
"""

from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator, Optional

from uab.adapters.base import ProviderAdapter
from uab.browser.base import PageHandle
from uab.core.logging import get_logger
from uab.adapters.turn import classify_empty_or_stale, stable_text, wait_for_text_change
from uab.models.types import ChatMessage, CompletionResult, ErrorInfo

logger = get_logger("adapters.gemini")

# ---------------------------------------------------------------------------
# Selector sets (ordered by preference). Update when Google changes the UI.
# ---------------------------------------------------------------------------

INPUT_SELECTORS = [
    "div[contenteditable='true'][aria-label*='prompt']",
    "div[contenteditable='true'][aria-label*='Enter a prompt']",
    "rich-textarea div[contenteditable='true']",
    "div.ql-editor[contenteditable='true']",
    "div[contenteditable='true']",
    "textarea[aria-label*='prompt']",
    "textarea",
    "[data-testid='prompt-input']",
]

SEND_BUTTON_SELECTORS = [
    "button[aria-label*='Send']",
    "button[aria-label*='Send message']",
    "button[data-testid='send-button']",
    "button.send-button",
    "button[mattooltip*='Send']",
]

STOP_BUTTON_SELECTORS = [
    "button[aria-label*='Stop']",
    "button[aria-label*='Stop generating']",
    "button[data-testid='stop-button']",
]

ASSISTANT_MESSAGE_SELECTORS = [
    "model-response",
    "div[data-message-author-role='model']",
    "div.response-container",
    "message-content",
    "div.model-response-text",
    "div[class*='response']",
    "div.markdown",
]

NEW_CHAT_SELECTORS = [
    "button[aria-label*='New chat']",
    "a[aria-label*='New chat']",
    "button:has-text('New chat')",
    "a:has-text('New chat')",
    "[data-testid='new-chat-button']",
]

LOGIN_INDICATORS = [
    "button:has-text('Sign in')",
    "a:has-text('Sign in')",
    "button:has-text('Log in')",
    "[data-testid='login-button']",
]


class GeminiAdapter(ProviderAdapter):
    BASE_URL = "https://gemini.google.com/app"

    def __init__(self, response_timeout: float = 180.0, poll_interval: float = 0.4):
        self.response_timeout = response_timeout
        self.poll_interval = poll_interval

    @property
    def name(self) -> str:
        return "gemini"

    @property
    def supported_models(self) -> list[str]:
        return [
            "gemini",
            "gemini-2.5-pro",
            "gemini-2.5-flash",
            "gemini-2.0-flash",
            "gemini-1.5-pro",
            "gemini-1.5-flash",
        ]

    async def send_message(
        self,
        page: PageHandle,
        messages: list[ChatMessage],
        *,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> CompletionResult:
        raw = self._raw(page)
        user_text = self._last_user_content(messages)
        if not user_text:
            raise ValueError("No user message found in messages")

        await self._ensure_ready(raw)
        # Snapshot before send to detect stale/duplicate DOM content
        baseline = await self._get_last_assistant_text(raw)

        await self._type_and_send(raw, user_text)
        await self._wait_for_generation_complete(raw)

        # Prefer text that differs from baseline (bounded wait)
        async def _get():
            return await self._get_last_assistant_text(raw)

        changed = await wait_for_text_change(
            _get,
            baseline,
            timeout=min(30.0, self.response_timeout),
            poll_interval=self.poll_interval,
        )
        if changed is not None:
            content = await stable_text(_get, stable_for=0.6, timeout=15.0)
        else:
            content = await self.extract_latest_response(page)

        err = classify_empty_or_stale(content, baseline)
        if err is not None:
            # Surface as recoverable provider error without executing anything
            raise RuntimeError(f"{err.code}: {err.message}")

        return CompletionResult(content=content, finish_reason="stop")

    async def stream_message(
        self,
        page: PageHandle,
        messages: list[ChatMessage],
        *,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> AsyncIterator[str]:
        raw = self._raw(page)
        user_text = self._last_user_content(messages)
        if not user_text:
            raise ValueError("No user message found in messages")

        await self._ensure_ready(raw)
        await self._type_and_send(raw, user_text)

        last_text = ""
        elapsed = 0.0
        while elapsed < self.response_timeout:
            current = await self._get_last_assistant_text(raw)
            if current and current != last_text:
                delta = current[len(last_text):] if current.startswith(last_text) else current
                if delta:
                    yield delta
                last_text = current

            if await self.is_generation_complete(page):
                final = await self._get_last_assistant_text(raw)
                if final and final != last_text:
                    delta = final[len(last_text):] if final.startswith(last_text) else final
                    if delta:
                        yield delta
                break

            await asyncio.sleep(self.poll_interval)
            elapsed += self.poll_interval
        else:
            logger.warning("stream_message timed out after %.1fs", self.response_timeout)

    async def start_new_conversation(self, page: PageHandle) -> Optional[str]:
        raw = self._raw(page)
        for sel in NEW_CHAT_SELECTORS:
            try:
                loc = raw.locator(sel).first
                if await loc.count() > 0 and await loc.is_visible():
                    await loc.click()
                    await asyncio.sleep(0.8)
                    logger.info("Started new Gemini conversation via selector %s", sel)
                    return None
            except Exception:
                continue
        await raw.goto(self.BASE_URL, wait_until="domcontentloaded")
        await asyncio.sleep(1.0)
        return None

    async def is_generation_complete(self, page: PageHandle) -> bool:
        raw = self._raw(page)
        for sel in STOP_BUTTON_SELECTORS:
            try:
                loc = raw.locator(sel).first
                if await loc.count() > 0 and await loc.is_visible():
                    return False
            except Exception:
                continue
        text = await self._get_last_assistant_text(raw)
        return bool(text and text.strip())

    async def extract_latest_response(self, page: PageHandle) -> str:
        raw = self._raw(page)
        text = await self._get_last_assistant_text(raw)
        return (text or "").strip()

    async def detect_errors(self, page: PageHandle) -> Optional[ErrorInfo]:
        raw = self._raw(page)
        for sel in LOGIN_INDICATORS:
            try:
                loc = raw.locator(sel).first
                if await loc.count() > 0 and await loc.is_visible():
                    return ErrorInfo(
                        code="not_logged_in",
                        message="Gemini login required. Please log in via the managed browser profile.",
                        recoverable=True,
                    )
            except Exception:
                continue

        body_text = ""
        try:
            body_text = (await raw.locator("body").inner_text()).lower()
        except Exception:
            pass

        if "too many requests" in body_text or "rate limit" in body_text or "quota" in body_text:
            return ErrorInfo(code="rate_limit", message="Gemini rate limit / quota detected", recoverable=True)
        if "something went wrong" in body_text or "network error" in body_text:
            return ErrorInfo(code="transient_error", message="Transient Gemini error", recoverable=True)

        return None

    async def is_healthy(self, page: PageHandle) -> bool:
        err = await self.detect_errors(page)
        if err and err.code == "not_logged_in":
            return False
        raw = self._raw(page)
        for sel in INPUT_SELECTORS:
            try:
                loc = raw.locator(sel).first
                if await loc.count() > 0:
                    return True
            except Exception:
                continue
        return False

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _raw(self, page: PageHandle) -> Any:
        if page.raw is None:
            raise RuntimeError("PageHandle has no raw page object")
        return page.raw

    def _last_user_content(self, messages: list[ChatMessage]) -> str:
        for msg in reversed(messages):
            role = msg.role.value if hasattr(msg.role, "value") else str(msg.role)
            if role == "user":
                return msg.content
        return ""

    async def _ensure_ready(self, raw: Any) -> None:
        url = raw.url or ""
        if "gemini.google.com" not in url:
            logger.info("Navigating to %s", self.BASE_URL)
            await raw.goto(self.BASE_URL, wait_until="domcontentloaded")
            await asyncio.sleep(1.5)

        for sel in INPUT_SELECTORS:
            try:
                await raw.wait_for_selector(sel, timeout=8000, state="visible")
                return
            except Exception:
                continue
        await asyncio.sleep(2.0)

    async def _find_first(self, raw: Any, selectors: list[str]):
        for sel in selectors:
            try:
                loc = raw.locator(sel).first
                if await loc.count() > 0:
                    return loc
            except Exception:
                continue
        return None

    async def _type_and_send(self, raw: Any, text: str) -> None:
        input_loc = await self._find_first(raw, INPUT_SELECTORS)
        if input_loc is None:
            raise RuntimeError(
                "Could not locate Gemini input box. "
                "Is the page logged in and fully loaded?"
            )

        await input_loc.click()
        try:
            await input_loc.fill("")
        except Exception:
            await raw.keyboard.press("Control+A")
            await raw.keyboard.press("Backspace")

        await input_loc.fill(text)
        await asyncio.sleep(0.2)

        send_loc = await self._find_first(raw, SEND_BUTTON_SELECTORS)
        if send_loc is not None:
            try:
                await send_loc.click()
                logger.debug("Sent message via send button")
                return
            except Exception as exc:
                logger.debug("Send button click failed (%s), trying Enter", exc)

        await raw.keyboard.press("Enter")
        logger.debug("Sent message via Enter key")

    async def _wait_for_generation_complete(self, raw: Any) -> None:
        elapsed = 0.0
        saw_stop = False
        while elapsed < self.response_timeout:
            stop_visible = False
            for sel in STOP_BUTTON_SELECTORS:
                try:
                    loc = raw.locator(sel).first
                    if await loc.count() > 0 and await loc.is_visible():
                        stop_visible = True
                        saw_stop = True
                        break
                except Exception:
                    continue

            if not stop_visible and saw_stop:
                await asyncio.sleep(0.3)
                return

            if not stop_visible and not saw_stop:
                text = await self._get_last_assistant_text(raw)
                if text and len(text.strip()) > 5:
                    await asyncio.sleep(0.6)
                    return

            await asyncio.sleep(self.poll_interval)
            elapsed += self.poll_interval

        logger.warning("Timed out waiting for Gemini generation (%.1fs)", self.response_timeout)

    async def _get_last_assistant_text(self, raw: Any) -> str:
        for sel in ASSISTANT_MESSAGE_SELECTORS:
            try:
                locs = raw.locator(sel)
                count = await locs.count()
                if count == 0:
                    continue
                last = locs.nth(count - 1)
                text = await last.inner_text()
                if text and text.strip():
                    return text.strip()
            except Exception:
                continue
        return ""
