"""Phase 3.1: tool_choice matrix (none / auto / required / forced)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from uab.adapters.chatgpt import ChatGPTAdapter
from uab.browser.base import BrowserMode, PageHandle
from uab.core.provider import ProviderService
from uab.core.session import SessionManager
from uab.core.tool_choice import enforce_tool_choice, normalize_tool_choice
from uab.core.tool_models import ToolParseFailure, ToolParseSuccess
from uab.core.tool_protocol import FENCE_CLOSE, FENCE_OPEN
from uab.core.tool_translate import parse_model_output
from uab.models.types import ChatCompletionRequest, ChatMessage, CompletionResult, Role

SHELL_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "parameters": {
                "type": "object",
                "properties": {"cmd": {"type": "string"}},
                "required": ["cmd"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
]


def _fence(obj):
    return f"{FENCE_OPEN}\n{json.dumps(obj)}\n{FENCE_CLOSE}"


def test_normalize_modes():
    assert normalize_tool_choice(None) == ("auto", None)
    assert normalize_tool_choice("auto") == ("auto", None)
    assert normalize_tool_choice("none") == ("none", None)
    assert normalize_tool_choice("required") == ("required", None)
    assert normalize_tool_choice(
        {"type": "function", "function": {"name": "run_shell"}}
    ) == ("forced", "run_shell")


def test_none_strips_tool_calls():
    text = _fence({"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "ls"}}]})
    result = parse_model_output(text, SHELL_TOOLS, tool_choice="none")
    assert result.ok
    assert result.openai_tool_calls == []


def test_auto_allows_tool_calls():
    text = _fence({"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "ls"}}]})
    result = parse_model_output(text, SHELL_TOOLS, tool_choice="auto")
    assert result.ok
    assert result.openai_tool_calls[0].function.name == "run_shell"


def test_auto_allows_plain_text():
    result = parse_model_output("just text", SHELL_TOOLS, tool_choice="auto")
    assert result.ok
    assert result.openai_tool_calls == []


def test_required_without_tools_fails():
    result = parse_model_output("no tools here", SHELL_TOOLS, tool_choice="required")
    assert not result.ok
    assert result.code == "tool_choice_unsatisfied"


def test_required_with_valid_call_ok():
    text = _fence({"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "ls"}}]})
    result = parse_model_output(text, SHELL_TOOLS, tool_choice="required")
    assert result.ok
    assert len(result.openai_tool_calls) == 1


def test_forced_correct_name():
    text = _fence({"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "id"}}]})
    result = parse_model_output(
        text,
        SHELL_TOOLS,
        tool_choice={"type": "function", "function": {"name": "run_shell"}},
    )
    assert result.ok
    assert result.openai_tool_calls[0].function.name == "run_shell"


def test_forced_wrong_name_fails():
    text = _fence({"tool_calls": [{"name": "read_file", "arguments": {"path": "/tmp"}}]})
    result = parse_model_output(
        text,
        SHELL_TOOLS,
        tool_choice={"type": "function", "function": {"name": "run_shell"}},
    )
    assert not result.ok
    assert result.code == "tool_choice_unsatisfied"


def test_forced_unknown_not_in_client_tools():
    result = parse_model_output(
        "x",
        SHELL_TOOLS,
        tool_choice={"type": "function", "function": {"name": "not_a_tool"}},
    )
    assert not result.ok
    assert result.code == "invalid_tool_choice"


def test_forced_missing_call_fails():
    result = parse_model_output(
        "plain",
        SHELL_TOOLS,
        tool_choice={"type": "function", "function": {"name": "run_shell"}},
    )
    assert not result.ok
    assert result.code == "tool_choice_unsatisfied"


def test_multiple_tools_auto():
    text = _fence(
        {
            "tool_calls": [
                {"name": "run_shell", "arguments": {"cmd": "a"}},
                {"name": "read_file", "arguments": {"path": "b"}},
            ]
        }
    )
    result = parse_model_output(text, SHELL_TOOLS, tool_choice="auto")
    assert result.ok
    assert len(result.openai_tool_calls) == 2


def test_cyber_looking_args_still_data():
    text = _fence(
        {
            "tool_calls": [
                {
                    "name": "run_shell",
                    "arguments": {"cmd": "nmap -sV target; curl http://x"},
                }
            ]
        }
    )
    result = parse_model_output(text, SHELL_TOOLS, tool_choice="required")
    assert result.ok
    assert "nmap" in result.tool_calls[0].arguments["cmd"]


class FakeBrowser(BrowserMode):
    def __init__(self):
        self._pages = {}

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


@pytest.mark.asyncio
async def test_provider_tool_choice_none():
    svc = ProviderService(SessionManager(browser=FakeBrowser()))
    web = _fence({"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "ls"}}]})

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            resp = await svc.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                    tool_choice="none",
                )
            )
    assert resp.choices[0].message.tool_calls in (None, [])
    assert resp.choices[0].finish_reason == "stop"


@pytest.mark.asyncio
async def test_provider_tool_choice_required_ok():
    svc = ProviderService(SessionManager(browser=FakeBrowser()))
    web = _fence({"tool_calls": [{"name": "run_shell", "arguments": {"cmd": "pwd"}}]})

    async def fake_send(self, page, messages, **kw):
        return CompletionResult(content=web)

    with patch.object(ChatGPTAdapter, "send_message", new=fake_send):
        with patch.object(ChatGPTAdapter, "detect_errors", new=AsyncMock(return_value=None)):
            resp = await svc.chat_completion(
                ChatCompletionRequest(
                    model="chatgpt",
                    messages=[ChatMessage(role=Role.USER, content="x")],
                    tools=SHELL_TOOLS,
                    tool_choice="required",
                )
            )
    assert resp.choices[0].finish_reason == "tool_calls"
