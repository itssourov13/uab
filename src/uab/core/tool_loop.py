"""Phase 3.2: multi-turn tool-call / tool-result association helpers.

Provider-independent. Client messages remain authoritative history.
Never executes tools. No hidden conversation memory.
"""

from __future__ import annotations

from typing import Any, Optional

from uab.core.tool_results import (
    ToolResultError,
    collect_prior_tool_call_ids,
    extract_and_validate_tool_results,
    is_tool_message,
)
from uab.models.types import ChatMessage


def ordered_tool_call_ids(messages: list[ChatMessage]) -> list[str]:
    """Deterministic order of tool_call ids as they appear in assistant history."""
    out: list[str] = []
    seen: set[str] = set()
    for m in messages:
        role = m.role.value if hasattr(m.role, "value") else str(m.role)
        if role.lower() != "assistant":
            continue
        for tc in m.tool_calls or []:
            if not isinstance(tc, dict):
                continue
            tid = tc.get("id")
            if isinstance(tid, str) and tid and tid not in seen:
                seen.add(tid)
                out.append(tid)
    return out


def associate_tool_results(
    messages: list[ChatMessage],
    *,
    strict: bool = True,
    max_results_per_id: int = 1,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate and associate role=tool messages with prior tool_call ids.

    When ``strict`` is True (Phase 3.2 default for multi-turn):
    - Missing tool_call_id → error (not included)
    - Unknown tool_call_id → error (orphan rejected from validated set)
    - Duplicate result for same id beyond max_results_per_id → error
    - Results ordered by first appearance of tool_call_id in assistant history,
      then by message order for ids not found
    """
    known_ordered = ordered_tool_call_ids(messages)
    known_set = set(known_ordered)

    # Strict: unknown ids are hard-rejected from validated list
    validated, errors = extract_and_validate_tool_results(
        messages,
        require_known_id=False,  # we enforce below for clearer codes
    )

    by_id: dict[str, list[dict[str, Any]]] = {}
    hard_errors = list(errors)
    accepted: list[dict[str, Any]] = []

    for rec in validated:
        tid = rec["tool_call_id"]
        if strict and known_set and tid not in known_set:
            hard_errors.append(
                {
                    "code": "orphan_tool_result",
                    "message": f"tool_call_id '{tid}' has no matching assistant tool_calls",
                    "tool_call_id": tid,
                }
            )
            continue
        if strict and not known_set:
            # Tool results with no prior tool_calls in history → orphan
            hard_errors.append(
                {
                    "code": "orphan_tool_result",
                    "message": f"tool_call_id '{tid}' has no prior assistant tool_calls in history",
                    "tool_call_id": tid,
                }
            )
            continue
        bucket = by_id.setdefault(tid, [])
        if len(bucket) >= max_results_per_id:
            hard_errors.append(
                {
                    "code": "duplicate_tool_result",
                    "message": f"Multiple tool results for tool_call_id '{tid}'",
                    "tool_call_id": tid,
                }
            )
            continue
        bucket.append(rec)
        accepted.append(rec)

    # Deterministic order: follow assistant tool_call order, then extras
    ordered: list[dict[str, Any]] = []
    placed: set[int] = set()
    for tid in known_ordered:
        for rec in by_id.get(tid, []):
            ordered.append(rec)
            placed.add(id(rec))
    for rec in accepted:
        if id(rec) not in placed:
            ordered.append(rec)

    return ordered, hard_errors


def history_has_uab_protocol(messages: list[ChatMessage]) -> bool:
    """True if client already included UAB protocol text (avoid double protocol)."""
    for m in messages:
        content = m.content or ""
        if "uab-tools-v1" in content or "```uab_tool_calls" in content:
            return True
    return False


def should_inject_protocol(messages: list[ChatMessage], *, tools_present: bool) -> bool:
    if not tools_present:
        return False
    # Always inject a fresh authoritative protocol for the current tools list,
    # but mark as single system block — caller must not also keep duplicate systems.
    return True


def summarize_assistant_tool_calls_once(msg: ChatMessage) -> str:
    """Compact prior tool_calls for web context without replaying full schemas."""
    if not msg.tool_calls:
        return msg.content or ""
    ids = []
    for tc in msg.tool_calls:
        if isinstance(tc, dict) and tc.get("id"):
            name = (tc.get("function") or {}).get("name") if isinstance(tc.get("function"), dict) else None
            ids.append(f"{tc.get('id')}:{name or '?'}")
    base = msg.content or ""
    note = "[prior tool_calls]: " + ", ".join(ids)
    if note in base:
        return base
    return (base + "\n" + note).strip() if base else note
