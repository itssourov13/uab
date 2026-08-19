"""Phase 4.4: Brain → UAB HTTP client (mocked transport)."""

from __future__ import annotations

import json

import httpx
import pytest

from agent_runtime.brain.base import BrainError
from agent_runtime.brain.openai_compat import OpenAICompatBrain
from agent_runtime.client.uab_http import UABHttpClient
from agent_runtime.config import RuntimeConfig
from agent_runtime.tasks.model import Task, TaskStatus
from agent_runtime.tools.registry import ToolRegistry, ToolSpec


def _config(**kw) -> RuntimeConfig:
    return RuntimeConfig(base_url="http://uab.test/v1", model="chatgpt", **kw)


class _MockTransport(httpx.AsyncBaseTransport):
    def __init__(self, handler):
        self.handler = handler

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await self.handler(request)


@pytest.mark.asyncio
async def test_text_response():
    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["model"] == "chatgpt"
        assert body["messages"][0]["content"] == "hi"
        assert "tools" not in body
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-1",
                "object": "chat.completion",
                "model": "chatgpt",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "hello"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    brain = OpenAICompatBrain(
        _config(),
        client=UABHttpClient(_config(), transport=_MockTransport(handler)),
    )
    turn = await brain.complete([{"role": "user", "content": "hi"}])
    assert turn.content == "hello"
    assert turn.finish_reason == "stop"
    assert not turn.has_tool_calls


@pytest.mark.asyncio
async def test_tool_calls_response():
    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["tools"]
        assert body["tool_choice"] == "auto"
        assert body["session_id"] == "sess-1"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-2",
                "model": "chatgpt",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "echo",
                                        "arguments": '{"text":"x"}',
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
            },
        )

    brain = OpenAICompatBrain(
        _config(),
        client=UABHttpClient(_config(), transport=_MockTransport(handler)),
    )
    tools = [
        {
            "type": "function",
            "function": {
                "name": "echo",
                "parameters": {"type": "object", "properties": {"text": {"type": "string"}}},
            },
        }
    ]
    turn = await brain.complete(
        [{"role": "user", "content": "echo"}],
        tools=tools,
        tool_choice="auto",
        session_id="sess-1",
    )
    assert turn.has_tool_calls
    assert turn.tool_calls[0]["function"]["name"] == "echo"
    assert turn.finish_reason == "tool_calls"
    # Phase 4.4: structured data only — no execution


@pytest.mark.asyncio
async def test_error_envelope():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={
                "error": {
                    "code": "not_logged_in",
                    "type": "gateway_error",
                    "message": "Please log in",
                    "retryable": False,
                    "recoverable": True,
                }
            },
        )

    brain = OpenAICompatBrain(
        _config(),
        client=UABHttpClient(_config(), transport=_MockTransport(handler)),
    )
    with pytest.raises(BrainError) as ei:
        await brain.complete([{"role": "user", "content": "x"}])
    assert ei.value.code == "not_logged_in"
    assert ei.value.http_status == 401


@pytest.mark.asyncio
async def test_api_token_header():
    seen = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}
                ]
            },
        )

    cfg = _config(api_token="secret")
    brain = OpenAICompatBrain(cfg, client=UABHttpClient(cfg, transport=_MockTransport(handler)))
    await brain.complete([{"role": "user", "content": "x"}])
    assert seen["auth"] == "Bearer secret"


def test_task_placeholder():
    t = Task(goal="demo")
    assert t.status == TaskStatus.CREATED
    assert t.id.startswith("task_")


def test_tool_registry_no_exec():
    reg = ToolRegistry()
    reg.register(ToolSpec.create("echo", description="Echo", risk_class="read"))
    assert reg.get("echo") is not None
    oai = reg.to_openai_tools()
    assert oai[0]["function"]["name"] == "echo"


def test_config_url():
    assert RuntimeConfig().chat_completions_url().endswith("/chat/completions")
