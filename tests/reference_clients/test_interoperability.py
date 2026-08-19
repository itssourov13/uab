"""Phase 3.5: reference-client interoperability against UAB (mocked providers)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from uab.adapters.chatgpt import ChatGPTAdapter
from uab.models.types import CompletionResult

from tests.reference_clients.harness import (
    FAKE_TOOLS,
    ReferenceClient,
    build_app_and_client,
    fence_tool_calls,
    stop_client,
)


@pytest.fixture
def uab():
    async def default_send(self, page, messages, **kw):
        return CompletionResult(content="plain reply")

    client, svc = build_app_and_client(web_responder=default_send)
    yield client, svc
    stop_client(client)


def _client(name: str, http, session_id=None) -> ReferenceClient:
    return ReferenceClient(name=name, client=http, session_id=session_id)


@pytest.mark.parametrize(
    "client_name",
    [
        "generic_sdk_client",
        "hermes_like_client",
        "openhands_like_client",
        "hackerai_like_client",
        "custom_agent_client",
        "curl_like_client",
    ],
)
def test_chat_only_all_reference_clients(uab, client_name):
    http, _ = uab
    rc = _client(client_name, http)
    data = rc.chat("Hello")
    assert data["_http_status"] == 200
    assert data["choices"][0]["message"]["content"] == "plain reply"
    assert data["choices"][0]["finish_reason"] == "stop"


def test_tools_to_tool_calls_generic_sdk(uab):
    http, _ = uab
    web = fence_tool_calls([{"name": "echo", "arguments": {"text": "hi"}}])

    async def send(self, page, messages, **kw):
        return CompletionResult(content=web)

    with patch.object(ChatGPTAdapter, "send_message", new=send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            rc = _client("generic_sdk_client", http)
            data = rc.chat("say hi", tools=FAKE_TOOLS, tool_choice="auto")
    assert data["_http_status"] == 200
    assert data["choices"][0]["finish_reason"] == "tool_calls"
    tcs = data["choices"][0]["message"]["tool_calls"]
    assert tcs[0]["function"]["name"] == "echo"
    assert isinstance(tcs[0]["function"]["arguments"], str)


def test_multi_tool_parallel_and_results_hermes_like(uab):
    http, _ = uab
    web = fence_tool_calls(
        [
            {"name": "echo", "arguments": {"text": "a"}},
            {"name": "calculator", "arguments": {"a": 2, "b": 3}},
        ]
    )

    async def send(self, page, messages, **kw):
        return CompletionResult(content=web)

    with patch.object(ChatGPTAdapter, "send_message", new=send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            rc = _client("hermes_like_client", http, session_id="hermes-1")
            data = rc.chat("do both", tools=FAKE_TOOLS)
    tcs = data["choices"][0]["message"]["tool_calls"]
    assert len(tcs) == 2
    # Client-side simulation
    rc.apply_tool_results(tcs)

    async def final(self, page, messages, **kw):
        blob = "\n".join(
            (m.get("content") if isinstance(m, dict) else getattr(m, "content", None)) or ""
            for m in messages
        ) if False else ""
        return CompletionResult(content="done parallel")

    # Second turn with history including role=tool
    with patch.object(ChatGPTAdapter, "send_message", new=final):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            data2 = rc.chat(tools=FAKE_TOOLS)
    assert data2["_http_status"] == 200
    assert "done" in data2["choices"][0]["message"]["content"]
    # History owned by client
    roles = [m["role"] for m in rc.history]
    assert "tool" in roles and roles.count("tool") == 2


def test_tool_choice_matrix_openhands_like(uab):
    http, _ = uab
    web = fence_tool_calls([{"name": "echo", "arguments": {"text": "x"}}])

    async def send(self, page, messages, **kw):
        return CompletionResult(content=web)

    with patch.object(ChatGPTAdapter, "send_message", new=send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            rc = _client("openhands_like_client", http)
            none = rc.chat("x", tools=FAKE_TOOLS, tool_choice="none")
            assert none["choices"][0].get("message", {}).get("tool_calls") in (None, [])
            # reset history for next
            rc.history = []
            reqd = rc.chat("x", tools=FAKE_TOOLS, tool_choice="required")
            assert reqd["choices"][0]["finish_reason"] == "tool_calls"
            rc.history = []
            forced = rc.chat(
                "x",
                tools=FAKE_TOOLS,
                tool_choice={"type": "function", "function": {"name": "echo"}},
            )
            assert forced["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "echo"


def test_five_round_loop_custom_agent(uab):
    http, _ = uab
    rc = _client("custom_agent_client", http, session_id="custom-loop")
    n = {"i": 0}

    async def send(self, page, messages, **kw):
        i = n["i"]
        n["i"] += 1
        if i < 5:
            return CompletionResult(
                content=fence_tool_calls(
                    [{"name": "echo", "arguments": {"text": f"r{i}"}}]
                )
            )
        return CompletionResult(content="final answer")

    with patch.object(ChatGPTAdapter, "send_message", new=send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            for i in range(5):
                data = rc.chat("go" if i == 0 else None, tools=FAKE_TOOLS)
                assert data["choices"][0]["finish_reason"] == "tool_calls"
                rc.apply_tool_results(data["choices"][0]["message"]["tool_calls"])
            data = rc.chat(tools=FAKE_TOOLS)
    assert data["choices"][0]["message"]["content"] == "final answer"
    assert sum(1 for m in rc.history if m["role"] == "tool") == 5


def test_session_isolation_hackerai_like(uab):
    http, _ = uab
    secrets = {}

    async def send(self, page, messages, **kw):
        blob = "\n".join(getattr(m, "content", None) or "" for m in messages)
        secrets.setdefault("blobs", []).append(blob)
        return CompletionResult(content="ok")

    with patch.object(ChatGPTAdapter, "send_message", new=send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            a = _client("hackerai_like_client", http, session_id="tab-A")
            b = _client("hackerai_like_client", http, session_id="tab-B")
            a.history = [
                {"role": "user", "content": "a"},
                {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "id": "call_a",
                            "type": "function",
                            "function": {"name": "echo", "arguments": '{"text":"SECRET_A"}'},
                        }
                    ],
                },
                {"role": "tool", "tool_call_id": "call_a", "content": "SECRET_A"},
            ]
            b.history = [
                {"role": "user", "content": "b"},
                {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "id": "call_b",
                            "type": "function",
                            "function": {"name": "echo", "arguments": '{"text":"SECRET_B"}'},
                        }
                    ],
                },
                {"role": "tool", "tool_call_id": "call_b", "content": "SECRET_B"},
            ]
            a.chat(tools=FAKE_TOOLS)
            b.chat(tools=FAKE_TOOLS)
    assert "SECRET_A" in secrets["blobs"][0]
    assert "SECRET_B" not in secrets["blobs"][0]
    assert "SECRET_B" in secrets["blobs"][1]
    assert "SECRET_A" not in secrets["blobs"][1]


def test_stream_chat_curl_like(uab):
    http, _ = uab

    async def stream(self, page, messages, **kw):
        yield "Hello"

    with patch.object(ChatGPTAdapter, "stream_message", new=stream):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            r = http.post(
                "/v1/chat/completions",
                json={
                    "model": "chatgpt",
                    "stream": True,
                    "messages": [{"role": "user", "content": "hi"}],
                },
            )
    assert r.status_code == 200
    assert "[DONE]" in r.text


def test_unknown_tool_rejected(uab):
    http, _ = uab
    web = fence_tool_calls([{"name": "not_allowed", "arguments": {}}])

    async def send(self, page, messages, **kw):
        return CompletionResult(content=web)

    with patch.object(ChatGPTAdapter, "send_message", new=send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            rc = _client("generic_sdk_client", http)
            data = rc.chat("x", tools=FAKE_TOOLS)
    assert data["choices"][0]["finish_reason"] == "stop"
    assert data["choices"][0]["message"].get("tool_calls") in (None, [])


def test_harmless_extra_fields(uab):
    http, _ = uab
    rc = _client("curl_like_client", http)
    data = rc.chat("hi", extra={"user": "u1", "n": 1, "presence_penalty": 0})
    assert data["_http_status"] == 200


def test_malformed_request_error(uab):
    http, _ = uab
    r = http.post("/v1/chat/completions", json={"model": "chatgpt", "messages": []})
    assert r.status_code == 400
    err = r.json()["error"]
    assert err["code"] == "invalid_request"
    assert "retryable" in err
