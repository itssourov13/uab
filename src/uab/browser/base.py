"""BrowserMode abstract interface.

All browser interaction must go through this interface so that
ExistingBrowserMode (CDP / Extension) can be added later without
changing Core or Adapters.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Optional


class PageHandle:
    """Opaque handle to a browser page/tab.

    Adapters receive this and must not assume a concrete Playwright Page.
    Concrete implementations may store the real page object internally.
    """

    def __init__(self, session_id: str, raw: Any = None):
        self.session_id = session_id
        self._raw = raw  # implementation detail; adapters should not touch

    @property
    def raw(self) -> Any:
        """Access the underlying page object (Playwright Page, CDP session, etc.)."""
        return self._raw


class BrowserMode(ABC):
    """Abstract browser control interface."""

    @abstractmethod
    async def start(self) -> None:
        """Start the browser backend (launch persistent context, connect via CDP, etc.)."""
        ...

    @abstractmethod
    async def stop(self) -> None:
        """Shut down the browser backend cleanly."""
        ...

    @abstractmethod
    async def is_healthy(self) -> bool:
        """Return True if the browser backend is usable."""
        ...

    @abstractmethod
    async def create_page(self, url: str, session_id: str) -> PageHandle:
        """Open a new page/tab navigated to the given URL and return a handle."""
        ...

    @abstractmethod
    async def get_page(self, session_id: str) -> Optional[PageHandle]:
        """Return an existing page handle by session_id, or None."""
        ...

    @abstractmethod
    async def close_page(self, session_id: str) -> None:
        """Close the page associated with session_id."""
        ...

    @abstractmethod
    async def list_pages(self) -> list[str]:
        """Return list of active session_ids that have open pages."""
        ...
