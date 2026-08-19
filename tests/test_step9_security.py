"""Step 9 validation: Security Policy + Approval."""

from __future__ import annotations

import pytest

from uab.core.security import (
    ApprovalMode,
    SecurityConfig,
    SecurityDecision,
    SecurityPolicy,
)
from uab.models.types import ChatCompletionRequest, ChatMessage, Role


def _req(content: str = "hello", model: str = "chatgpt") -> ChatCompletionRequest:
    return ChatCompletionRequest(
        model=model,
        messages=[ChatMessage(role=Role.USER, content=content)],
    )


def test_length_limit_blocks():
    policy = SecurityPolicy(SecurityConfig(max_message_length=10))
    d = policy.check_request(_req("this is way too long for the limit"))
    assert d.allowed is False
    assert "max_message_length" in d.reason


def test_length_limit_allows():
    policy = SecurityPolicy(SecurityConfig(max_message_length=1000))
    d = policy.check_request(_req("short"))
    assert d.allowed is True


def test_rate_limit():
    policy = SecurityPolicy(SecurityConfig(rate_limit_per_minute=3))
    for _ in range(3):
        d = policy.check_request(_req(), provider="chatgpt")
        assert d.allowed is True
        policy.record_request("chatgpt")
    d = policy.check_request(_req(), provider="chatgpt")
    assert d.allowed is False
    assert "Rate limit" in d.reason


def test_rate_limit_per_provider():
    policy = SecurityPolicy(SecurityConfig(rate_limit_per_minute=1))
    policy.record_request("chatgpt")
    d1 = policy.check_request(_req(), provider="chatgpt")
    assert d1.allowed is False
    d2 = policy.check_request(_req(model="gemini"), provider="gemini")
    assert d2.allowed is True


def test_approval_mode_off():
    policy = SecurityPolicy(SecurityConfig(approval_mode=ApprovalMode.OFF))
    d = policy.check_request(_req(), is_new_session=True)
    assert d.allowed is True
    assert d.requires_approval is False


def test_approval_mode_always():
    policy = SecurityPolicy(SecurityConfig(approval_mode=ApprovalMode.ALWAYS))
    d = policy.check_request(_req(), is_new_session=False)
    assert d.allowed is True
    assert d.requires_approval is True


def test_approval_mode_on_new_session():
    policy = SecurityPolicy(SecurityConfig(approval_mode=ApprovalMode.ON_NEW_SESSION))
    d_new = policy.check_request(_req(), is_new_session=True, session_id="s1")
    assert d_new.requires_approval is True
    d_old = policy.check_request(_req(), is_new_session=False, session_id="s1")
    # not yet approved
    assert d_old.requires_approval is False  # only new sessions trigger


@pytest.mark.asyncio
async def test_approve_if_needed_auto_when_no_callback():
    policy = SecurityPolicy(SecurityConfig(approval_mode=ApprovalMode.ALWAYS))
    d = policy.check_request(_req())
    assert d.requires_approval is True
    # No callback → auto-approve with warning
    d2 = await policy.approve_if_needed(d, _req(), provider="chatgpt")
    assert d2.allowed is True


@pytest.mark.asyncio
async def test_approve_if_needed_deny():
    async def deny(reason, request):
        return False

    policy = SecurityPolicy(
        SecurityConfig(approval_mode=ApprovalMode.ALWAYS, approval_callback=deny)
    )
    d = policy.check_request(_req())
    d2 = await policy.approve_if_needed(d, _req(), provider="chatgpt")
    assert d2.allowed is False
    assert "denied" in d2.reason.lower()


@pytest.mark.asyncio
async def test_approve_if_needed_allow():
    async def allow(reason, request):
        return True

    policy = SecurityPolicy(
        SecurityConfig(approval_mode=ApprovalMode.ALWAYS, approval_callback=allow)
    )
    d = policy.check_request(_req(), session_id="s99")
    d2 = await policy.approve_if_needed(d, _req(), session_id="s99", provider="chatgpt")
    assert d2.allowed is True
    assert "s99" in policy._approved_sessions


@pytest.mark.asyncio
async def test_provider_service_respects_length_limit():
    """Integration: ProviderService raises on length violation."""
    from unittest.mock import MagicMock, AsyncMock, patch
    from uab.core.provider import ProviderService
    from uab.core.session import SessionManager
    from uab.browser.base import BrowserMode, PageHandle

    class FB(BrowserMode):
        async def start(self): pass
        async def stop(self): pass
        async def is_healthy(self): return True
        async def create_page(self, url, sid): return PageHandle(sid, MagicMock())
        async def get_page(self, sid): return None
        async def close_page(self, sid): pass
        async def list_pages(self): return []

    sm = SessionManager(browser=FB())
    policy = SecurityPolicy(SecurityConfig(max_message_length=5))
    svc = ProviderService(sm, security=policy)
    req = _req("this is too long")
    from uab.core.errors import GatewayError
    with pytest.raises(GatewayError) as ei:
        await svc.chat_completion(req)
    assert ei.value.code in ("security_denied", "rate_limited")
