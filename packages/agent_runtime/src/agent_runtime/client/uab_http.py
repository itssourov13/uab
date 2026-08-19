"""OpenAI-compatible HTTP client for UAB (or any compatible gateway)."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from agent_runtime.brain.base import AssistantTurn, BrainError
from agent_runtime.config import RuntimeConfig


class UABHttpClient:
    def __init__(self, config: RuntimeConfig, *, transport: Optional[httpx.AsyncBaseTransport] = None):
        self.config = config
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.config.api_token:
            h["Authorization"] = f"Bearer {self.config.api_token}"
        return h

    async def chat_completions(self, body: dict[str, Any]) -> dict[str, Any]:
        url = self.config.chat_completions_url()
        timeout = httpx.Timeout(self.config.request_timeout_s)
        async with httpx.AsyncClient(transport=self._transport, timeout=timeout) as client:
            resp = await client.post(url, json=body, headers=self._headers())
        try:
            data = resp.json()
        except Exception:
            raise BrainError(
                "invalid_response",
                f"Non-JSON response from brain endpoint (HTTP {resp.status_code})",
                http_status=resp.status_code,
            )
        if resp.status_code >= 400:
            err = data.get("error") if isinstance(data, dict) else None
            if isinstance(err, dict):
                raise BrainError(
                    str(err.get("code") or "gateway_error"),
                    str(err.get("message") or resp.text),
                    http_status=resp.status_code,
                    retryable=err.get("retryable", False),
                    details={k: v for k, v in err.items() if k not in ("code", "message")},
                )
            raise BrainError(
                "gateway_error",
                f"HTTP {resp.status_code}: {resp.text[:300]}",
                http_status=resp.status_code,
            )
        return data

    @staticmethod
    def parse_assistant_turn(data: dict[str, Any]) -> AssistantTurn:
        choices = data.get("choices") or []
        if not choices:
            raise BrainError("empty_response", "No choices in completion response")
        choice = choices[0]
        msg = choice.get("message") or {}
        tool_calls = msg.get("tool_calls") or []
        if not isinstance(tool_calls, list):
            tool_calls = []
        return AssistantTurn(
            content=msg.get("content"),
            tool_calls=tool_calls,
            finish_reason=choice.get("finish_reason"),
            raw=data,
            model=data.get("model"),
        )
