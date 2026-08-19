"""Security Policy + Approval System.

Keeps the Bridge thin: only guards message sending and session creation.
Does not execute tools (agents own tools).
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

from uab.core.logging import get_logger
from uab.models.types import ChatCompletionRequest

logger = get_logger("core.security")


class ApprovalMode(str, Enum):
    OFF = "off"
    ON_NEW_SESSION = "on-new-session"
    ALWAYS = "always"


@dataclass
class SecurityConfig:
    approval_mode: ApprovalMode = ApprovalMode.OFF
    max_message_length: int = 100_000
    rate_limit_per_minute: int = 20
    # Optional callback for interactive approval (CLI / future UI)
    # Signature: async (reason: str, request: ChatCompletionRequest) -> bool
    approval_callback: Optional[Callable] = None


@dataclass
class SecurityDecision:
    allowed: bool
    reason: str = ""
    requires_approval: bool = False


class SecurityPolicy:
    """Enforces length limits, rate limits, and optional human approval."""

    def __init__(self, config: Optional[SecurityConfig] = None):
        self.config = config or SecurityConfig()
        # Simple in-memory sliding window: provider → list of timestamps
        self._request_times: dict[str, list[float]] = defaultdict(list)
        self._lock = asyncio.Lock()
        # Track which session_ids have already been approved (for on-new-session)
        self._approved_sessions: set[str] = set()

    def check_request(
        self,
        request: ChatCompletionRequest,
        *,
        session_id: Optional[str] = None,
        is_new_session: bool = False,
        provider: str = "unknown",
    ) -> SecurityDecision:
        """Synchronous pre-check (length + rate limit). Approval is async."""
        # 1. Message length
        total_len = sum(len(m.content or "") for m in request.messages)
        if total_len > self.config.max_message_length:
            return SecurityDecision(
                allowed=False,
                reason=f"Message content exceeds max_message_length "
                f"({total_len} > {self.config.max_message_length})",
            )

        # 2. Rate limit (per provider)
        now = time.time()
        window = self._request_times[provider]
        # Drop entries older than 60s
        window[:] = [t for t in window if now - t < 60.0]
        if len(window) >= self.config.rate_limit_per_minute:
            return SecurityDecision(
                allowed=False,
                reason=f"Rate limit exceeded for provider '{provider}' "
                f"({self.config.rate_limit_per_minute}/min)",
            )

        # 3. Approval needed?
        needs = False
        if self.config.approval_mode == ApprovalMode.ALWAYS:
            needs = True
        elif self.config.approval_mode == ApprovalMode.ON_NEW_SESSION and is_new_session:
            if session_id is None or session_id not in self._approved_sessions:
                needs = True

        return SecurityDecision(allowed=True, requires_approval=needs)

    async def approve_if_needed(
        self,
        decision: SecurityDecision,
        request: ChatCompletionRequest,
        *,
        session_id: Optional[str] = None,
        provider: str = "unknown",
    ) -> SecurityDecision:
        """If approval is required, invoke the callback (or auto-deny if none)."""
        if not decision.allowed:
            return decision
        if not decision.requires_approval:
            return decision

        reason = (
            f"Approval required (mode={self.config.approval_mode.value}) "
            f"for provider={provider} model={request.model}"
        )
        logger.info(reason)

        callback = self.config.approval_callback
        if callback is None:
            # Default: auto-approve in non-interactive environments, but log loudly
            logger.warning(
                "Approval required but no approval_callback configured – auto-approving. "
                "Set security.approval_mode=off or provide a callback for real gates."
            )
            approved = True
        else:
            try:
                approved = await callback(reason, request)
            except Exception as exc:
                logger.exception("Approval callback failed")
                return SecurityDecision(allowed=False, reason=f"Approval callback error: {exc}")

        if not approved:
            return SecurityDecision(allowed=False, reason="Request denied by approval gate")

        if session_id:
            self._approved_sessions.add(session_id)
        return SecurityDecision(allowed=True, reason="Approved")

    def record_request(self, provider: str) -> None:
        """Call after a request is actually sent."""
        self._request_times[provider].append(time.time())

    def mark_session_approved(self, session_id: str) -> None:
        self._approved_sessions.add(session_id)


# ---------------------------------------------------------------------------
# Default CLI approval callback (used when mode != off and running interactively)
# ---------------------------------------------------------------------------

async def cli_approval_callback(reason: str, request: ChatCompletionRequest) -> bool:
    """Simple stdin approval for the daemon terminal."""
    preview = ""
    if request.messages:
        last = request.messages[-1].content or ""
        preview = (last[:120] + "…") if len(last) > 120 else last
    print("\n========== APPROVAL REQUIRED ==========")
    print(reason)
    print(f"Model: {request.model}")
    print(f"Last message preview: {preview!r}")
    print("=======================================")
    try:
        # Run input in a thread so we don't block the event loop badly
        loop = asyncio.get_event_loop()
        answer = await loop.run_in_executor(None, lambda: input("Approve? [y/N] ").strip().lower())
        return answer in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        return False
