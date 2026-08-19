"""Convert validated tool calls to OpenAI-compatible structures.

Also high-level: text + client tools → success/failure result (no execution).
Not wired into ProviderService in Phase 2.1.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Optional, Union

from uab.core.tool_models import (
    OpenAIToolCall,
    OpenAIToolCallFunction,
    ParsedToolCall,
    ToolParseFailure,
    ToolParseSuccess,
)
from uab.core.tool_parse import (
    extract_fenced_blocks,
    parse_json_payload,
    select_primary_fence,
    strip_fences,
)
from uab.core.tool_validate import ToolValidationError, validate_tool_calls_document


def synthetic_tool_call_id(name: str, arguments: dict[str, Any], index: int) -> str:
    """Deterministic id: call_uab_<hash12> from name+args+index."""
    payload = json.dumps({"n": name, "a": arguments, "i": index}, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
    return f"call_uab_{digest}"


def to_openai_tool_calls(calls: list[ParsedToolCall]) -> list[OpenAIToolCall]:
    """Map internal ParsedToolCall list → OpenAI tool_calls objects."""
    out: list[OpenAIToolCall] = []
    used_ids: set[str] = set()
    for i, c in enumerate(calls):
        cid = c.id if c.id and c.id not in used_ids else synthetic_tool_call_id(c.name, c.arguments, i)
        # If model id collided, fall back to synthetic
        if cid in used_ids:
            cid = synthetic_tool_call_id(c.name, c.arguments, i)
        used_ids.add(cid)
        out.append(
            OpenAIToolCall(
                id=cid,
                type="function",
                function=OpenAIToolCallFunction(
                    name=c.name,
                    arguments=json.dumps(c.arguments, ensure_ascii=False),
                ),
            )
        )
    return out


def parse_model_output(
    text: str,
    client_tools: list[dict[str, Any]],
    *,
    additional_properties: bool = True,
    tool_choice: Any = None,
) -> Union[ToolParseSuccess, ToolParseFailure]:
    """Extract → parse JSON → validate → OpenAI tool_calls → enforce tool_choice.

    Returns structured success or failure. Never executes tools.
    If no fence is present, returns success with empty tool_calls and assistant text
    (then tool_choice=required/forced may convert that to failure).
    """
    assistant_text = strip_fences(text or "")
    blocks = extract_fenced_blocks(text or "")

    from uab.core.tool_choice import enforce_tool_choice

    if not blocks:
        return enforce_tool_choice(
            ToolParseSuccess(tool_calls=[], openai_tool_calls=[], assistant_text=assistant_text),
            client_tools,
            tool_choice,
        )

    raw = select_primary_fence(blocks)
    if raw is None:
        return enforce_tool_choice(
            ToolParseSuccess(tool_calls=[], openai_tool_calls=[], assistant_text=assistant_text),
            client_tools,
            tool_choice,
        )

    try:
        doc = parse_json_payload(raw)
    except json.JSONDecodeError as exc:
        return enforce_tool_choice(
            ToolParseFailure(
                code="malformed_json",
                message=f"Tool-call fence contained invalid JSON: {exc}",
                assistant_text=assistant_text,
                details={"raw_preview": raw[:200]},
            ),
            client_tools,
            tool_choice,
        )

    try:
        validated = validate_tool_calls_document(
            doc,
            client_tools,
            additional_properties=additional_properties,
        )
    except ToolValidationError as exc:
        return enforce_tool_choice(
            ToolParseFailure(
                code=exc.code,
                message=exc.message,
                assistant_text=assistant_text,
                details=exc.details,
            ),
            client_tools,
            tool_choice,
        )

    openai_calls = to_openai_tool_calls(validated)
    result: Union[ToolParseSuccess, ToolParseFailure] = ToolParseSuccess(
        tool_calls=validated,
        openai_tool_calls=openai_calls,
        assistant_text=assistant_text,
        raw_fence=raw,
    )
    return enforce_tool_choice(result, client_tools, tool_choice)


