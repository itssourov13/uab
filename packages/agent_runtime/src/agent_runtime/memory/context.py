"""ContextBuilder — bounded messages for the brain (Phase 4.10)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional

from agent_runtime.memory.estimate import estimate_chars
from agent_runtime.memory.provider import MemoryProvider
from agent_runtime.memory.types import MemoryDurability, MemoryLayer, MemoryRecord, ToolObservation
from agent_runtime.tasks.model import Task


@dataclass
class ContextBudget:
    max_messages: int = 40
    max_context_chars: int = 32_000
    max_tool_observations: int = 12
    max_observation_chars: int = 4_000
    max_single_message_chars: int = 8_000


@dataclass
class BuiltContext:
    messages: list[dict[str, Any]]
    compacted: bool = False
    truncated_observations: int = 0
    estimated_chars: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


def truncate_text(text: str, max_chars: int) -> tuple[str, bool]:
    if text is None:
        return "", False
    if len(text) <= max_chars:
        return text, False
    head = max_chars // 2
    tail = max_chars - head - 32
    if tail < 0:
        return text[:max_chars] + "…[truncated]", True
    return text[:head] + "\n…[truncated]…\n" + text[-tail:], True


class ContextBuilder:
    def __init__(self, budget: Optional[ContextBudget] = None):
        self.budget = budget or ContextBudget()

    def bound_observation(self, obs: ToolObservation) -> ToolObservation:
        raw = obs.content
        if not isinstance(raw, str):
            try:
                raw = json.dumps(raw, ensure_ascii=False)
            except Exception:
                raw = str(raw)
        text, trunc = truncate_text(raw or "", self.budget.max_observation_chars)
        summary = obs.summary or (text[:200] + ("…" if len(text) > 200 else ""))
        return ToolObservation(
            tool_call_id=obs.tool_call_id,
            tool_name=obs.tool_name,
            status=obs.status,
            content=text,
            summary=summary,
            metadata=dict(obs.metadata or {}),
            timestamp=obs.timestamp,
            truncated=trunc or obs.truncated,
        )

    def build(
        self,
        task: Task,
        *,
        history_messages: list[dict[str, Any]],
        memory: Optional[MemoryProvider] = None,
        system_prompt: Optional[str] = None,
    ) -> BuiltContext:
        b = self.budget
        messages: list[dict[str, Any]] = []
        compacted = False
        trunc_obs = 0

        # 1. System
        sys = system_prompt or ""
        if sys:
            s, _ = truncate_text(sys, b.max_single_message_chars)
            messages.append({"role": "system", "content": s})

        # 2. Objective + constraints (never drop)
        constraints = {
            "task_id": task.id,
            "goal": task.goal,
            "scope": task.scope,
            "policy_profile": task.policy_profile,
            "cancel_requested": task.cancel_requested,
            "status": task.status.value if hasattr(task.status, "value") else str(task.status),
        }
        messages.append(
            {
                "role": "system",
                "content": "Task context (authoritative):\n"
                + json.dumps(constraints, ensure_ascii=False)[: b.max_single_message_chars],
            }
        )

        # 3. Durable findings from memory
        if memory is not None:
            findings = memory.list(task.id, durability=MemoryDurability.DURABLE)
            if findings:
                lines = []
                for f in findings[-20:]:
                    lines.append(f"- [{f.type}] {str(f.content)[:200]}")
                messages.append(
                    {
                        "role": "system",
                        "content": "Important findings:\n" + "\n".join(lines),
                    }
                )

        # 4. Conversation history (bounded, prefer recent)
        hist = [dict(m) for m in history_messages]
        # Drop duplicate leading system if we already injected
        while hist and hist[0].get("role") == "system":
            hist.pop(0)

        # Bound tool message bodies
        bounded_hist: list[dict[str, Any]] = []
        for m in hist:
            m = dict(m)
            if m.get("role") == "tool" and isinstance(m.get("content"), str):
                content, was = truncate_text(m["content"], b.max_observation_chars)
                m["content"] = content
                if was:
                    trunc_obs += 1
            elif isinstance(m.get("content"), str):
                content, _ = truncate_text(m["content"], b.max_single_message_chars)
                m["content"] = content
            bounded_hist.append(m)

        # Keep last N messages
        if len(bounded_hist) > b.max_messages:
            overflow = bounded_hist[: -b.max_messages]
            bounded_hist = bounded_hist[-b.max_messages :]
            compacted = True
            # Compact overflow into a single system note (deterministic, no LLM)
            if memory is not None:
                summary = f"Compacted {len(overflow)} older messages."
                memory.add(
                    MemoryRecord(
                        task_id=task.id,
                        session_id=task.session_id,
                        type="context_compaction",
                        content=summary,
                        layer=MemoryLayer.TASK,
                        durability=MemoryDurability.TASK_LOCAL,
                        metadata={"compacted_count": len(overflow)},
                    )
                )
            messages.append(
                {
                    "role": "system",
                    "content": f"[context compacted: {len(overflow)} older messages omitted]",
                }
            )

        messages.extend(bounded_hist)

        # Enforce total char budget from the end
        total = sum(estimate_chars(m) for m in messages)
        if total > b.max_context_chars and len(messages) > 3:
            compacted = True
            # Drop middle messages preferentially (keep first 2 system + tail)
            head = messages[:2]
            tail = messages[2:]
            while tail and sum(estimate_chars(m) for m in head + tail) > b.max_context_chars:
                # drop oldest of tail
                tail.pop(0)
            messages = head + tail

        est = sum(estimate_chars(m) for m in messages)
        return BuiltContext(
            messages=messages,
            compacted=compacted,
            truncated_observations=trunc_obs,
            estimated_chars=est,
            metadata={"max_messages": b.max_messages},
        )
