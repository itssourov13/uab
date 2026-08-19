"""Provider-independent capability advertisement for /v1/models.

Phase 2.4: reports what UAB's translation/gateway path supports.
Does not imply native provider tool APIs or any tool execution inside UAB.
"""

from __future__ import annotations

from typing import Any, Optional


# Default feature flags for the UAB translation gateway
DEFAULT_TOOL_TRANSLATION_ENABLED = True


def get_gateway_capabilities(
    *,
    tool_translation_enabled: bool = DEFAULT_TOOL_TRANSLATION_ENABLED,
) -> dict[str, Any]:
    """Return capability flags for models exposed via UAB.

    - tools=True means non-streaming OpenAI-compatible tool_calls translation
      (Phases 2.1–2.3) is available when the client sends ``tools``.
    - tool_stream=False: streaming tool calls are not implemented (Phase 2.5).
    - vision=False: multimodal not implemented.
    """
    tools = bool(tool_translation_enabled)
    return {
        "chat": True,
        "streaming": True,
        "tools": tools,
        "tool_stream": False,
        "vision": False,
        # Explicit note for clients/docs (non-OpenAI extension)
        "tools_mode": "uab_translation" if tools else "disabled",
    }


def model_list_entry(
    model_id: str,
    *,
    tool_translation_enabled: bool = DEFAULT_TOOL_TRANSLATION_ENABLED,
    owned_by: str = "universal-ai-bridge",
) -> dict[str, Any]:
    """One OpenAI-style model object with UAB capability metadata."""
    return {
        "id": model_id,
        "object": "model",
        "owned_by": owned_by,
        "capabilities": get_gateway_capabilities(
            tool_translation_enabled=tool_translation_enabled,
        ),
    }
