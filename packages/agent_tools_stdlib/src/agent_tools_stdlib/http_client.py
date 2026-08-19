"""Generic HTTP request plugin — network:out, size/redirect limits."""

from __future__ import annotations

from typing import Any, Optional
from urllib.parse import urlparse

import httpx

from agent_runtime.executor.plugin import PluginContext, PluginResult, ToolPlugin
from agent_runtime.tools.spec import RiskClass, ToolSpec


class HttpRequestPlugin(ToolPlugin):
    def __init__(
        self,
        *,
        max_body_bytes: int = 256_000,
        max_redirects: int = 3,
        default_timeout_s: float = 30.0,
        allowed_schemes: Optional[tuple[str, ...]] = None,
    ):
        self.max_body_bytes = max_body_bytes
        self.max_redirects = max_redirects
        self._default_timeout = default_timeout_s
        self.allowed_schemes = allowed_schemes or ("http", "https")

    @property
    def plugin_id(self) -> str:
        return "stdlib.http_request"

    @property
    def tool_spec(self) -> ToolSpec:
        return ToolSpec.create(
            "http_request",
            description="HTTP request (GET/POST/...). Requires network:out and policy/scope allow.",
            parameters={
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "method": {"type": "string"},
                    "headers": {"type": "object"},
                    "body": {"type": "string"},
                    "timeout_s": {"type": "number"},
                },
                "required": ["url"],
            },
            risk_class=RiskClass.NETWORK,
            permissions=["network:out"],
            plugin_id=self.plugin_id,
            default_timeout_s=self._default_timeout,
        )

    async def execute(self, arguments: dict[str, Any], context: PluginContext) -> PluginResult:
        url = str(arguments.get("url") or "")
        parsed = urlparse(url)
        if parsed.scheme not in self.allowed_schemes:
            raise ValueError(f"scheme not allowed: {parsed.scheme}")
        method = str(arguments.get("method") or "GET").upper()
        headers = arguments.get("headers") if isinstance(arguments.get("headers"), dict) else {}
        # Strip sensitive hop-by-hop headers from being set carelessly is not our job;
        # never log Authorization values in metadata.
        safe_headers = {k: v for k, v in headers.items() if k.lower() not in ("authorization", "cookie")}
        timeout = float(arguments.get("timeout_s") or self._default_timeout)
        body = arguments.get("body")

        async with httpx.AsyncClient(
            follow_redirects=True,
            max_redirects=self.max_redirects,
            timeout=timeout,
        ) as client:
            resp = await client.request(method, url, headers=headers, content=body)

        text = resp.text
        truncated = False
        if len(text.encode("utf-8", errors="replace")) > self.max_body_bytes:
            text = text.encode("utf-8", errors="replace")[: self.max_body_bytes].decode(
                "utf-8", errors="replace"
            ) + "\n…[truncated]"
            truncated = True

        return PluginResult(
            output={
                "status_code": resp.status_code,
                "headers": dict(list(resp.headers.items())[:40]),
                "body": text,
                "url": str(resp.url),
                "truncated": truncated,
            },
            metadata={"plugin_id": self.plugin_id, "request_headers_keys": list(safe_headers.keys())},
        )
