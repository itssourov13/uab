"""OpenAI tool_choice normalization and post-parse enforcement (Phase 3.1).

Provider-independent. Never executes tools.
Client tools remain the sole allow-list.
"""

from __future__ import annotations

from typing import Any, Optional, Union

from uab.core.tool_models import ToolParseFailure, ToolParseSuccess
from uab.core.tool_protocol import tools_to_openai_schemas


def normalize_tool_choice(tool_choice: Any) -> tuple[str, Optional[str]]:
    """Return (mode, forced_name).

    mode is one of: none, auto, required, forced.
    forced_name is set only for mode=forced.
    """
    if tool_choice is None or tool_choice == "auto":
        return "auto", None
    if tool_choice == "none":
        return "none", None
    if tool_choice == "required":
        return "required", None
    if isinstance(tool_choice, dict):
        if tool_choice.get("type") == "function":
            fn = tool_choice.get("function") or {}
            name = fn.get("name") if isinstance(fn, dict) else None
            if isinstance(name, str) and name.strip():
                return "forced", name.strip()
        # OpenAI also allows {"type": "auto"} etc. — treat unknown as auto
        t = tool_choice.get("type")
        if t == "none":
            return "none", None
        if t == "required":
            return "required", None
        if t == "auto":
            return "auto", None
    if isinstance(tool_choice, str) and tool_choice.strip():
        # Bare function name (non-standard but convenient)
        return "forced", tool_choice.strip()
    return "auto", None


def forced_name_in_client_tools(name: str, client_tools: list[dict[str, Any]]) -> bool:
    specs = tools_to_openai_schemas(client_tools)
    return any(s.get("name") == name for s in specs)


def enforce_tool_choice(
    parsed: Union[ToolParseSuccess, ToolParseFailure],
    client_tools: list[dict[str, Any]],
    tool_choice: Any,
) -> Union[ToolParseSuccess, ToolParseFailure]:
    """Apply tool_choice policy after parse/validate.

    - none: strip any tool_calls (model may have ignored instructions)
    - auto: pass through
    - required: fail if no valid tool_calls (do not fabricate)
    - forced: fail if missing, wrong, or unknown name; keep only matching calls
    """
    mode, forced = normalize_tool_choice(tool_choice)

    if mode == "forced" and forced is not None:
        if not forced_name_in_client_tools(forced, client_tools):
            return ToolParseFailure(
                code="invalid_tool_choice",
                message=(
                    f'tool_choice forced function "{forced}" is not in the '
                    "client-provided tools list"
                ),
                assistant_text=getattr(parsed, "assistant_text", "") or "",
                details={"forced_name": forced},
            )

    if isinstance(parsed, ToolParseFailure):
        # For required/forced, parse failure already means no valid tool call
        if mode in ("required", "forced"):
            return ToolParseFailure(
                code="tool_choice_unsatisfied",
                message=(
                    f"tool_choice={mode!r} was not satisfied: {parsed.code}: {parsed.message}"
                ),
                assistant_text=parsed.assistant_text,
                details={"mode": mode, "forced_name": forced, "parse_code": parsed.code},
            )
        return parsed

    # ToolParseSuccess
    if mode == "none":
        if parsed.tool_calls or parsed.openai_tool_calls:
            return ToolParseSuccess(
                tool_calls=[],
                openai_tool_calls=[],
                assistant_text=parsed.assistant_text or "",
                raw_fence=None,
            )
        return parsed

    if mode == "auto":
        return parsed

    if mode == "required":
        if not parsed.openai_tool_calls:
            return ToolParseFailure(
                code="tool_choice_unsatisfied",
                message="tool_choice=required but the model produced no valid tool_calls",
                assistant_text=parsed.assistant_text or "",
                details={"mode": "required"},
            )
        return parsed

    if mode == "forced" and forced is not None:
        if not parsed.openai_tool_calls:
            return ToolParseFailure(
                code="tool_choice_unsatisfied",
                message=f'tool_choice requires function "{forced}" but no valid tool_calls were produced',
                assistant_text=parsed.assistant_text or "",
                details={"mode": "forced", "forced_name": forced},
            )
        # Keep only calls to the forced name; reject if any other name present
        matching = [c for c in parsed.tool_calls if c.name == forced]
        matching_oai = [
            c for c in parsed.openai_tool_calls if c.function.name == forced
        ]
        others = [c.name for c in parsed.tool_calls if c.name != forced]
        if others:
            return ToolParseFailure(
                code="tool_choice_unsatisfied",
                message=(
                    f'tool_choice forced "{forced}" but model requested other tools: {others}'
                ),
                assistant_text=parsed.assistant_text or "",
                details={"mode": "forced", "forced_name": forced, "others": others},
            )
        if not matching_oai:
            return ToolParseFailure(
                code="tool_choice_unsatisfied",
                message=f'tool_choice forced "{forced}" was not among validated tool_calls',
                assistant_text=parsed.assistant_text or "",
                details={"mode": "forced", "forced_name": forced},
            )
        return ToolParseSuccess(
            tool_calls=matching,
            openai_tool_calls=matching_oai,
            assistant_text=parsed.assistant_text or "",
            raw_fence=parsed.raw_fence,
        )

    return parsed
