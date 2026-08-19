"""Session Manager – maps client session_id → browser page + adapter.

Phase 2.6: explicit isolation by session_id; client message history remains
authoritative (UAB does not treat the web thread as source of truth).
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Optional

from uab.adapters.base import ProviderAdapter
from uab.adapters.registry import AdapterRegistry, registry as default_registry
from uab.browser.base import BrowserMode, PageHandle
from uab.core.logging import get_logger
from uab.core.session_ids import default_session_key, validate_session_id
from uab.models.types import SessionInfo, SessionStatus

logger = get_logger("core.session")


class Session:
    """Runtime session: one browser page bound to one provider adapter."""

    def __init__(
        self,
        id: str,
        provider: str,
        adapter: ProviderAdapter,
        page: PageHandle,
        model: Optional[str] = None,
        conversation_id: Optional[str] = None,
        *,
        client_session_id: Optional[str] = None,
        page_id: Optional[str] = None,
    ):
        # Public session id == storage key (client session_id or default:{provider})
        self.id = id
        self.provider = provider
        self.adapter = adapter
        self.page = page
        self.page_id = page_id or (page.session_id if page else id)
        self.model = model
        self.conversation_id = conversation_id
        self.client_session_id = client_session_id
        self.status = SessionStatus.ACTIVE
        self.created_at = datetime.now(timezone.utc)
        self.last_used = self.created_at
        self.request_count = 0
        self._lock = asyncio.Lock()

    def touch(self) -> None:
        self.last_used = datetime.now(timezone.utc)
        self.request_count += 1

    def to_info(self) -> SessionInfo:
        return SessionInfo(
            id=self.id,
            provider=self.provider,
            conversation_id=self.conversation_id,
            model=self.model,
            status=self.status,
            created_at=self.created_at,
            last_used=self.last_used,
        )


class SessionManager:
    """Creates and tracks sessions with explicit isolation by session_id."""

    def __init__(
        self,
        browser: BrowserMode,
        adapter_registry: Optional[AdapterRegistry] = None,
        default_provider: str = "chatgpt",
    ):
        self.browser = browser
        self.registry = adapter_registry or default_registry
        self.default_provider = default_provider
        self._sessions: dict[str, Session] = {}
        self._lock = asyncio.Lock()

        self._provider_urls = {
            "chatgpt": "https://chatgpt.com",
            "gemini": "https://gemini.google.com/app",
            "grok": "https://x.com/i/grok",
        }

    async def get_or_create_session(
        self,
        *,
        model: Optional[str] = None,
        provider: Optional[str] = None,
        session_id: Optional[str] = None,
        force_new: bool = False,
    ) -> Session:
        """Resolve a session.

        Rules (Phase 2.6):
        - ``session_id`` is validated; path-like / oversized ids rejected.
        - Explicit ``session_id`` never falls through to another client's session.
        - Omitted ``session_id`` uses an internal per-provider default key
          (``default:{provider}``) so providers do not cross-contaminate.
        - ``force_new`` replaces the target key with a fresh browser page.
        - Unknown explicit id → create new session under that id.
        """
        adapter = self._resolve_adapter(model=model, provider=provider)
        resolved_provider = adapter.name

        client_sid = validate_session_id(session_id)
        if client_sid is not None:
            key = client_sid
        else:
            key = default_session_key(resolved_provider)

        async with self._lock:
            if force_new and key in self._sessions:
                await self._drop_session_unlocked(key)

            if key in self._sessions and not force_new:
                sess = self._sessions[key]
                if sess.status == SessionStatus.ACTIVE:
                    # Provider mismatch: do not reuse across providers
                    if sess.provider != resolved_provider:
                        logger.info(
                            "Session %s provider mismatch (%s vs %s); recreating",
                            key,
                            sess.provider,
                            resolved_provider,
                        )
                        await self._drop_session_unlocked(key)
                    else:
                        page = await self.browser.get_page(sess.page_id)
                        if page is not None:
                            sess.page = page
                            sess.model = model or sess.model
                            sess.touch()
                            logger.debug("Reusing session key=%s page=%s", key, sess.page_id)
                            return sess
                        sess.status = SessionStatus.DEAD

            return await self._create_session(
                adapter=adapter,
                model=model,
                storage_key=key,
                client_session_id=client_sid,
            )

    async def get_session(self, session_id: str) -> Optional[Session]:
        try:
            key = validate_session_id(session_id)
        except Exception:
            return None
        if key is None:
            return None
        return self._sessions.get(key)

    async def list_sessions(self) -> list[SessionInfo]:
        return [s.to_info() for s in self._sessions.values()]

    async def close_session(self, session_id: str) -> None:
        try:
            key = validate_session_id(session_id) or session_id
        except Exception:
            key = session_id  # allow internal keys from list_sessions
        async with self._lock:
            await self._drop_session_unlocked(key)

    async def close_all(self) -> None:
        async with self._lock:
            keys = list(self._sessions.keys())
            for key in keys:
                await self._drop_session_unlocked(key)

    def _resolve_adapter(
        self,
        *,
        model: Optional[str] = None,
        provider: Optional[str] = None,
    ) -> ProviderAdapter:
        if provider:
            adapter = self.registry.get_by_provider(provider)
            if adapter is None:
                raise ValueError(f"Unknown provider: {provider}")
            return adapter

        if model:
            adapter = self.registry.get_by_model(model)
            if adapter is not None:
                return adapter

        adapter = self.registry.get_by_provider(self.default_provider)
        if adapter is None:
            raise ValueError(f"Default provider '{self.default_provider}' not registered")
        return adapter

    async def _create_session(
        self,
        *,
        adapter: ProviderAdapter,
        model: Optional[str] = None,
        storage_key: str,
        client_session_id: Optional[str] = None,
    ) -> Session:
        # Internal browser page id stays unique even if client reuses logical key after force_new
        page_id = f"page-{uuid.uuid4().hex[:12]}"
        url = self._provider_urls.get(adapter.name, "about:blank")

        logger.info(
            "Creating session key=%s provider=%s page=%s",
            storage_key,
            adapter.name,
            page_id,
        )
        page = await self.browser.create_page(url, page_id)

        sess = Session(
            id=storage_key,
            provider=adapter.name,
            adapter=adapter,
            page=page,
            model=model,
            client_session_id=client_session_id,
            page_id=page_id,
        )
        self._sessions[storage_key] = sess
        sess.touch()
        return sess

    async def _drop_session_unlocked(self, key: str) -> None:
        sess = self._sessions.pop(key, None)
        if sess is None:
            return
        sess.status = SessionStatus.DEAD
        try:
            await self.browser.close_page(sess.page_id)
        except Exception as exc:
            logger.warning("Error closing page for session %s: %s", key, exc)
        logger.info("Closed session key=%s", key)
