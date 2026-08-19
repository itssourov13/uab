"""Optional, privacy-conscious gateway observability (Phase 3.6).

OFF by default. Never executes tools. Does not log secrets or tool args by default.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from uab.core.logging import get_logger

logger = get_logger("observability")

# Stable event names
EVT_REQUEST_RECEIVED = "request_received"
EVT_REQUEST_VALIDATED = "request_validated"
EVT_SESSION_SELECTED = "session_selected"
EVT_PROVIDER_SELECTED = "provider_selected"
EVT_PROVIDER_REQUEST_STARTED = "provider_request_started"
EVT_PROVIDER_RESPONSE_RECEIVED = "provider_response_received"
EVT_TOOL_TRANSLATION_STARTED = "tool_translation_started"
EVT_TOOL_CALL_PARSED = "tool_call_parsed"
EVT_TOOL_CALL_REJECTED = "tool_call_rejected"
EVT_TOOL_RESULT_RECEIVED = "tool_result_received"
EVT_COMPLETION_FINISHED = "completion_finished"
EVT_GATEWAY_ERROR = "gateway_error"
EVT_RETRY_STARTED = "retry_started"
EVT_RETRY_FINISHED = "retry_finished"

_SECRET_RE = re.compile(
    r"(?i)(api[_-]?key|authorization|bearer\s+\S+|cookie|password|token)=?\S*"
)


@dataclass
class ObservabilityConfig:
    enabled: bool = False
    level: str = "INFO"
    log_tool_names: bool = True
    log_tool_arguments: bool = False
    log_provider_content: bool = False


@dataclass
class Metrics:
    total_requests: int = 0
    successful_requests: int = 0
    gateway_errors: int = 0
    retry_count: int = 0
    tool_call_count: int = 0
    tool_call_rejection_count: int = 0
    provider_latency_ms_sum: float = 0.0
    request_latency_ms_sum: float = 0.0

    def snapshot(self) -> dict[str, Any]:
        return {
            "total_requests": self.total_requests,
            "successful_requests": self.successful_requests,
            "gateway_errors": self.gateway_errors,
            "retry_count": self.retry_count,
            "tool_call_count": self.tool_call_count,
            "tool_call_rejection_count": self.tool_call_rejection_count,
            "provider_latency_ms_sum": self.provider_latency_ms_sum,
            "request_latency_ms_sum": self.request_latency_ms_sum,
        }


def redact(text: str) -> str:
    if not text:
        return text
    return _SECRET_RE.sub("[REDACTED]", text)


def new_request_id() -> str:
    return f"req_{uuid.uuid4().hex[:12]}"


class Observability:
    """In-process event emitter + counters. Safe no-op when disabled."""

    def __init__(self, config: Optional[ObservabilityConfig] = None):
        self.config = config or ObservabilityConfig()
        self.metrics = Metrics()
        self._lock = threading.Lock()
        self._hooks: list[Callable[[str, dict[str, Any]], None]] = []

    def add_hook(self, hook: Callable[[str, dict[str, Any]], None]) -> None:
        self._hooks.append(hook)

    def emit(self, event: str, **fields: Any) -> None:
        if not self.config.enabled:
            return
        payload = {k: v for k, v in fields.items() if v is not None}
        # Never log tool arguments unless explicitly enabled
        if not self.config.log_tool_arguments:
            payload.pop("tool_arguments", None)
            payload.pop("arguments", None)
        if not self.config.log_tool_names:
            payload.pop("tool_name", None)
            payload.pop("tool_names", None)
        if not self.config.log_provider_content:
            payload.pop("content", None)
            payload.pop("provider_content", None)
        # Redact string fields
        for k, v in list(payload.items()):
            if isinstance(v, str):
                payload[k] = redact(v)
        logger.info("event=%s %s", event, payload)
        for hook in self._hooks:
            try:
                hook(event, payload)
            except Exception:
                pass

    def on_request(self) -> str:
        rid = new_request_id()
        with self._lock:
            self.metrics.total_requests += 1
        self.emit(EVT_REQUEST_RECEIVED, request_id=rid)
        return rid

    def on_success(self, request_id: str, *, duration_ms: float = 0.0) -> None:
        with self._lock:
            self.metrics.successful_requests += 1
            self.metrics.request_latency_ms_sum += duration_ms
        self.emit(EVT_COMPLETION_FINISHED, request_id=request_id, duration_ms=duration_ms)

    def on_error(self, request_id: str, code: str, **fields: Any) -> None:
        with self._lock:
            self.metrics.gateway_errors += 1
        self.emit(EVT_GATEWAY_ERROR, request_id=request_id, code=code, **fields)

    def on_retry(self, request_id: str) -> None:
        with self._lock:
            self.metrics.retry_count += 1
        self.emit(EVT_RETRY_STARTED, request_id=request_id)

    def on_tool_calls(self, request_id: str, names: list[str], *, ok: bool) -> None:
        with self._lock:
            if ok:
                self.metrics.tool_call_count += len(names)
            else:
                self.metrics.tool_call_rejection_count += 1
        if ok:
            self.emit(
                EVT_TOOL_CALL_PARSED,
                request_id=request_id,
                tool_names=names if self.config.log_tool_names else None,
                count=len(names),
            )
        else:
            self.emit(
                EVT_TOOL_CALL_REJECTED,
                request_id=request_id,
                count=len(names),
            )


# Process-wide default (disabled)
_default = Observability(ObservabilityConfig(enabled=False))


def get_observability() -> Observability:
    return _default


def configure_observability(config: ObservabilityConfig) -> Observability:
    global _default
    _default = Observability(config)
    return _default
