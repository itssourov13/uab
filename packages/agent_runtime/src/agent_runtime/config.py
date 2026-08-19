"""Runtime configuration (Phase 4.4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class RuntimeConfig:
    """Configuration for the autonomous runtime process."""

    base_url: str = "http://127.0.0.1:3927/v1"
    model: str = "chatgpt"
    api_token: Optional[str] = None
    request_timeout_s: float = 120.0
    default_session_id: Optional[str] = None
    max_iterations: int = 20
    extra: dict = field(default_factory=dict)

    def chat_completions_url(self) -> str:
        base = self.base_url.rstrip("/")
        if base.endswith("/v1"):
            return f"{base}/chat/completions"
        return f"{base}/v1/chat/completions"
