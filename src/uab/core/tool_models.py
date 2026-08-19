"""Typed models for Phase 2.1 tool-call foundation."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class ToolFunctionSpec(BaseModel):
    """One client-provided function tool."""

    name: str
    description: str = ""
    parameters: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})


class ParsedToolCall(BaseModel):
    """Internal validated tool call (pre-OpenAI conversion)."""

    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    # Optional id from model; synthetic id assigned on convert if missing/invalid
    id: Optional[str] = None


class OpenAIToolCallFunction(BaseModel):
    name: str
    arguments: str  # JSON string per OpenAI chat completions


class OpenAIToolCall(BaseModel):
    id: str
    type: str = "function"
    function: OpenAIToolCallFunction


class ToolParseSuccess(BaseModel):
    ok: bool = True
    tool_calls: list[ParsedToolCall] = Field(default_factory=list)
    openai_tool_calls: list[OpenAIToolCall] = Field(default_factory=list)
    assistant_text: str = ""
    raw_fence: Optional[str] = None


class ToolParseFailure(BaseModel):
    ok: bool = False
    code: str
    message: str
    assistant_text: str = ""
    details: dict[str, Any] = Field(default_factory=dict)


# Discriminated via .ok in callers; both are structured data only.
