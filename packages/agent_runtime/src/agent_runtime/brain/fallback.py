"""Optional primary→fallback BrainBackend (Phase 4.15). Policy/executor unchanged."""

from __future__ import annotations

from typing import Any, Optional

from agent_runtime.brain.base import AssistantTurn, BrainBackend, BrainError


class FallbackBrain(BrainBackend):
    """Try primary; on retryable BrainError, try fallback once per call."""

    def __init__(
        self,
        primary: BrainBackend,
        fallback: Optional[BrainBackend] = None,
        *,
        fallback_on: Optional[set[str]] = None,
    ):
        self.primary = primary
        self.fallback = fallback
        self.fallback_on = fallback_on or {
            "timeout",
            "provider_unavailable",
            "empty_response",
            "stale_response",
            "rate_limited",
            "gateway_error",
        }

    async def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: Optional[list[dict[str, Any]]] = None,
        tool_choice: Any = None,
        session_id: Optional[str] = None,
        model: Optional[str] = None,
        stream: bool = False,
        extra: Optional[dict[str, Any]] = None,
    ) -> AssistantTurn:
        try:
            return await self.primary.complete(
                messages,
                tools=tools,
                tool_choice=tool_choice,
                session_id=session_id,
                model=model,
                stream=stream,
                extra=extra,
            )
        except BrainError as err:
            if self.fallback is None or err.code not in self.fallback_on:
                raise
            return await self.fallback.complete(
                messages,
                tools=tools,
                tool_choice=tool_choice,
                session_id=session_id,
                model=model,
                stream=stream,
                extra=extra,
            )
