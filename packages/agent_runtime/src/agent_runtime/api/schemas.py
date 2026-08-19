"""API request/response models (versioned, not internal domain objects)."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class BudgetIn(BaseModel):
    max_iterations: int = 20
    max_tool_calls: Optional[int] = None
    max_wall_time_s: Optional[float] = None


class TaskCreateRequest(BaseModel):
    goal: str
    scope: dict[str, Any] = Field(default_factory=dict)
    policy_profile: Optional[str] = None
    model: Optional[str] = None
    session_id: Optional[str] = None
    budgets: BudgetIn = Field(default_factory=BudgetIn)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TaskResponse(BaseModel):
    task_id: str
    status: str
    goal: str
    session_id: Optional[str] = None
    iteration_count: int = 0
    tool_call_count: int = 0
    cancel_requested: bool = False
    checkpoint_ref: Optional[str] = None
    policy_profile: Optional[str] = None
    scope: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    loop_state: Optional[str] = None


class ApprovalItem(BaseModel):
    approval_id: str
    tool_call_id: str
    tool_name: str
    reason: str = ""


class ApprovalDecision(BaseModel):
    decision: str  # approve | deny


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
