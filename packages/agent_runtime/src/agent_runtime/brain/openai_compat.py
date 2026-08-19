"""OpenAI-compatible BrainBackend using UABHttpClient."""

from __future__ import annotations

from typing import Any, Optional

from agent_runtime.brain.base import AssistantTurn, BrainBackend
from agent_runtime.client.uab_http import UABHttpClient
from agent_runtime.config import RuntimeConfig


class OpenAICompatBrain(BrainBackend):
    def __init__(self, config: RuntimeConfig, *, client: Optional[UABHttpClient] = None):
        self.config = config
        self.client = client or UABHttpClient(config)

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
        if stream:
            raise NotImplementedError("Streaming brain not implemented in Phase 4.4")
        body: dict[str, Any] = {
            "model": model or self.config.model,
            "messages": messages,
            "stream": False,
        }
        if tools is not None:
            body["tools"] = tools
        if tool_choice is not None:
            body["tool_choice"] = tool_choice
        sid = session_id if session_id is not None else self.config.default_session_id
        if sid:
            body["session_id"] = sid
        if extra:
            body.update(extra)
        data = await self.client.chat_completions(body)
        return self.client.parse_assistant_turn(data)
