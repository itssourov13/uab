"""Reusable OpenAI-compatible client harness against a TestClient UAB app.

Simulates agent loops with fake in-memory tools only. Never calls real shell,
network, or filesystem from tool handlers used in tests.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Optional
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from uab.adapters.chatgpt import ChatGPTAdapter
from uab.browser.base import BrowserMode, PageHandle
from uab.core.provider import ProviderService
from uab.core.session import SessionManager
from uab.core.tool_protocol import FENCE_CLOSE, FENCE_OPEN
from uab.models.types import CompletionResult
from uab.server import create_app


class FakeBrowser(BrowserMode):
    def __init__(self):
        self._pages: dict = {}

    async def start(self): pass
    async def stop(self): self._pages.clear()
    async def is_healthy(self): return True
    async def create_page(self, url, session_id):
        page = MagicMock(url=url, is_closed=MagicMock(return_value=False))
        self._pages[session_id] = page
        return PageHandle(session_id=session_id, raw=page)
    async def get_page(self, session_id):
        p = self._pages.get(session_id)
        return PageHandle(session_id=session_id, raw=p) if p else None
    async def close_page(self, session_id): self._pages.pop(session_id, None)
    async def list_pages(self): return list(self._pages.keys())


# Deterministic fake tools (client-side only)
FAKE_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "echo",
            "description": "Echo a string",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculator",
            "description": "Add two numbers",
            "parameters": {
                "type": "object",
                "properties": {
                    "a": {"type": "number"},
                    "b": {"type": "number"},
                },
                "required": ["a", "b"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "structured_data_lookup",
            "description": "Lookup a demo key",
            "parameters": {
                "type": "object",
                "properties": {"key": {"type": "string"}},
                "required": ["key"],
            },
        },
    },
]


def fake_execute(name: str, arguments: dict[str, Any]) -> str:
    """Client-side only. No shell/network/fs."""
    if name == "echo":
        return str(arguments.get("text", ""))
    if name == "calculator":
        return str(float(arguments.get("a", 0)) + float(arguments.get("b", 0)))
    if name == "structured_data_lookup":
        demo = {"version": "uab-ref", "status": "ok"}
        return json.dumps({"key": arguments.get("key"), "value": demo.get(arguments.get("key"), None)})
    return json.dumps({"error": f"unknown fake tool {name}"})


def fence_tool_calls(calls: list[dict[str, Any]]) -> str:
    return f"{FENCE_OPEN}\n{json.dumps({'tool_calls': calls})}\n{FENCE_CLOSE}"


@dataclass
class ReferenceClient:
    """Minimal OpenAI-shaped client over UAB TestClient."""

    name: str
    client: TestClient
    history: list[dict[str, Any]] = field(default_factory=list)
    session_id: Optional[str] = None
    model: str = "chatgpt"

    def chat(
        self,
        content: Optional[str] = None,
        *,
        tools: Optional[list] = None,
        tool_choice: Any = None,
        stream: bool = False,
        extra: Optional[dict] = None,
    ) -> dict[str, Any]:
        if content is not None:
            self.history.append({"role": "user", "content": content})
        body: dict[str, Any] = {
            "model": self.model,
            "messages": list(self.history),
            "stream": stream,
        }
        if tools is not None:
            body["tools"] = tools
        if tool_choice is not None:
            body["tool_choice"] = tool_choice
        if self.session_id:
            body["session_id"] = self.session_id
        if extra:
            body.update(extra)
        r = self.client.post("/v1/chat/completions", json=body)
        data = r.json()
        data["_http_status"] = r.status_code
        data["_raw_text"] = r.text
        if r.status_code == 200 and not stream:
            msg = data["choices"][0]["message"]
            # Client owns memory: append assistant turn
            asst: dict[str, Any] = {"role": "assistant", "content": msg.get("content")}
            if msg.get("tool_calls"):
                asst["tool_calls"] = msg["tool_calls"]
            self.history.append(asst)
        return data

    def apply_tool_results(self, tool_calls: list[dict[str, Any]]) -> None:
        """Simulate client-side tool execution and append role=tool messages."""
        for tc in tool_calls:
            fn = tc.get("function") or {}
            name = fn.get("name", "")
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            result = fake_execute(name, args if isinstance(args, dict) else {})
            self.history.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.get("id"),
                    "content": result,
                }
            )


def build_app_and_client(
    *,
    web_responder: Optional[Callable[..., Any]] = None,
) -> tuple[TestClient, ProviderService]:
    """Create UAB TestClient with mocked ChatGPT adapter send/stream."""
    sm = SessionManager(browser=FakeBrowser())
    svc = ProviderService(sm)
    app = create_app(svc, tool_translation_enabled=True)

    if web_responder is None:
        async def web_responder(self, page, messages, **kw):
            return CompletionResult(content="ok")

    patcher_send = patch.object(ChatGPTAdapter, "send_message", new=web_responder)
    patcher_err = patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None))
    patcher_send.start()
    patcher_err.start()

    client = TestClient(app)
    # Attach stop hooks
    client._uab_patchers = (patcher_send, patcher_err)  # type: ignore
    return client, svc


def stop_client(client: TestClient) -> None:
    for p in getattr(client, "_uab_patchers", ()):
        try:
            p.stop()
        except Exception:
            pass
