"""Shared types for UniversalAIBridge."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


class Role(str, Enum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ChatMessage(BaseModel):
    role: Role | str
    content: Optional[str] = None
    name: Optional[str] = None
    # OpenAI tool_calls on assistant messages (Phase 2.2+)
    tool_calls: Optional[list[dict[str, Any]]] = None
    # OpenAI tool result linkage
    tool_call_id: Optional[str] = None


class ChatCompletionRequest(BaseModel):
    """OpenAI-compatible chat completion request (subset)."""

    model: str
    messages: list[ChatMessage]
    stream: bool = False
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    # Phase 2.2: client-provided tools (authoritative list)
    tools: Optional[list[dict[str, Any]]] = None
    tool_choice: Optional[Any] = None
    # Extra / unknown fields
    extra: dict[str, Any] = Field(default_factory=dict)


class ChatCompletionChoice(BaseModel):
    index: int = 0
    message: ChatMessage
    finish_reason: Optional[str] = "stop"


class ChatCompletionUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ChatCompletionResponse(BaseModel):
    id: str = Field(default_factory=lambda: f"chatcmpl-{uuid4().hex[:12]}")
    object: str = "chat.completion"
    created: int = Field(default_factory=lambda: int(datetime.now(timezone.utc).timestamp()))
    model: str
    choices: list[ChatCompletionChoice]
    usage: Optional[ChatCompletionUsage] = None


class ChatCompletionChunkDelta(BaseModel):
    role: Optional[str] = None
    content: Optional[str] = None
    # Phase 2.5: full tool_calls only on final buffered chunk (never partial)
    tool_calls: Optional[list[dict[str, Any]]] = None


class ChatCompletionChunkChoice(BaseModel):
    index: int = 0
    delta: ChatCompletionChunkDelta
    finish_reason: Optional[str] = None


class ChatCompletionChunk(BaseModel):
    id: str
    object: str = "chat.completion.chunk"
    created: int
    model: str
    choices: list[ChatCompletionChunkChoice]


class SessionStatus(str, Enum):
    ACTIVE = "active"
    DEGRADED = "degraded"
    DEAD = "dead"


class SessionInfo(BaseModel):
    id: str
    provider: str
    conversation_id: Optional[str] = None
    model: Optional[str] = None
    status: SessionStatus = SessionStatus.ACTIVE
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_used: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CompletionResult(BaseModel):
    """Internal result returned by adapters."""

    content: str
    conversation_id: Optional[str] = None
    finish_reason: str = "stop"
    raw: Optional[dict[str, Any]] = None


class ErrorInfo(BaseModel):
    code: str
    message: str
    recoverable: bool = False


class BrowserModeName(str, Enum):
    MANAGED = "managed"
    EXISTING = "existing"
