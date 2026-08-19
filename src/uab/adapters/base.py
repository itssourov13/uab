"""ProviderAdapter abstract interface.

Every web AI provider (ChatGPT, Gemini, Grok, future ones) implements this.
Adapters only receive PageHandle objects and must not import Playwright directly.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import AsyncIterator, Optional

from uab.browser.base import PageHandle
from uab.models.types import ChatMessage, CompletionResult, ErrorInfo


class ProviderAdapter(ABC):
    """Common interface for all web AI provider adapters."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Canonical provider name, e.g. 'chatgpt', 'gemini', 'grok'."""
        ...

    @property
    @abstractmethod
    def supported_models(self) -> list[str]:
        """Model identifiers this adapter can handle."""
        ...

    @abstractmethod
    async def send_message(
        self,
        page: PageHandle,
        messages: list[ChatMessage],
        *,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> CompletionResult:
        """Send messages and return the full completion (non-streaming)."""
        ...

    @abstractmethod
    async def stream_message(
        self,
        page: PageHandle,
        messages: list[ChatMessage],
        *,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> AsyncIterator[str]:
        """Send messages and yield content chunks as they appear."""
        ...
        yield  # pragma: no cover

    @abstractmethod
    async def start_new_conversation(self, page: PageHandle) -> Optional[str]:
        """Start a fresh conversation and return its ID if available."""
        ...

    @abstractmethod
    async def is_generation_complete(self, page: PageHandle) -> bool:
        """Return True when the current generation has finished."""
        ...

    @abstractmethod
    async def extract_latest_response(self, page: PageHandle) -> str:
        """Extract the text of the latest assistant message."""
        ...

    @abstractmethod
    async def detect_errors(self, page: PageHandle) -> Optional[ErrorInfo]:
        """Detect rate-limit, CAPTCHA, login expiry, or other error states."""
        ...

    @abstractmethod
    async def is_healthy(self, page: PageHandle) -> bool:
        """Return True if the page looks usable for this provider."""
        ...
