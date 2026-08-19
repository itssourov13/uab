"""Extract fenced tool-call blocks and parse JSON from untrusted model text."""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from uab.core.tool_protocol import FENCE_CLOSE, FENCE_OPEN

# Non-greedy body between fences; DOTALL for multiline JSON
_FENCE_RE = re.compile(
    re.escape(FENCE_OPEN) + r"\s*(.*?)\s*" + re.escape(FENCE_CLOSE),
    re.DOTALL | re.IGNORECASE,
)


def extract_fenced_blocks(text: str) -> list[str]:
    """Return raw JSON payloads from all ``uab_tool_calls`` fences."""
    if not text:
        return []
    return [m.group(1).strip() for m in _FENCE_RE.finditer(text)]


def strip_fences(text: str) -> str:
    """Remove tool-call fences; remaining text is treated as assistant content."""
    if not text:
        return ""
    return _FENCE_RE.sub("", text).strip()


def parse_json_payload(raw: str) -> Any:
    """Parse JSON; raises json.JSONDecodeError on failure."""
    return json.loads(raw)


def select_primary_fence(blocks: list[str]) -> Optional[str]:
    """Prefer the last non-empty fence (models often retry in later blocks)."""
    for b in reversed(blocks):
        if b.strip():
            return b
    return None
