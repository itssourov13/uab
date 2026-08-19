"""OpenAI-compatible HTTP server for UniversalAIBridge.

Phase 1:
- Accept full OpenAI-compatible bodies (tools/tool_choice/etc. ignored safely).
- Structured error codes in OpenAI-ish envelopes.
- Streaming + non-streaming preserved.
"""

from __future__ import annotations

from typing import Any, AsyncIterator, Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from uab.core.auth import api_token_middleware, resolve_api_token
from uab.core.capabilities import DEFAULT_TOOL_TRANSLATION_ENABLED, model_list_entry
from uab.core.session_ids import validate_session_id
from uab.core.errors import GatewayError, INVALID_REQUEST, INTERNAL
from uab.core.logging import get_logger
from uab.core.provider import ProviderService
from uab.models.types import ChatCompletionRequest, ChatMessage

logger = get_logger("server")

# Fields we understand; everything else is stored in request.extra and ignored.
_KNOWN_TOP_LEVEL = {
    "model",
    "messages",
    "stream",
    "temperature",
    "max_tokens",
    "max_completion_tokens",
    "session_id",
    "force_new_session",
    # Accepted but ignored in Phase 1 (no tool calling yet):
    "tools",
    "tool_choice",
    "functions",
    "function_call",
    "response_format",
    "user",
    "n",
    "stop",
    "presence_penalty",
    "frequency_penalty",
    "logit_bias",
    "logprobs",
    "top_logprobs",
    "top_p",
    "seed",
    "parallel_tool_calls",
    "metadata",
}


def _normalize_content(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for p in content:
            if isinstance(p, str):
                parts.append(p)
            elif isinstance(p, dict):
                if p.get("type") == "text":
                    parts.append(str(p.get("text", "")))
                # image_url / other multimodal: ignored in Phase 1
        return " ".join(parts)
    return str(content)


def parse_chat_completion_body(body: dict[str, Any]) -> tuple[ChatCompletionRequest, Optional[str], bool]:
    """Parse an OpenAI-compatible body without failing on extra fields.

    Phase 2.2: ``tools`` / ``tool_choice`` are passed through for non-streaming translation.
    """
    if not isinstance(body, dict):
        raise GatewayError(INVALID_REQUEST, "JSON body must be an object", http_status=400)

    raw_messages = body.get("messages")
    if not isinstance(raw_messages, list) or len(raw_messages) == 0:
        raise GatewayError(
            INVALID_REQUEST,
            "messages must be a non-empty array",
            http_status=400,
        )

    messages: list[ChatMessage] = []
    for i, m in enumerate(raw_messages):
        if not isinstance(m, dict):
            raise GatewayError(
                INVALID_REQUEST,
                f"messages[{i}] must be an object",
                http_status=400,
            )
        role = m.get("role", "user")
        content = _normalize_content(m.get("content", ""))
        name = m.get("name")
        tool_call_id = m.get("tool_call_id")
        tool_calls = m.get("tool_calls")
        if tool_calls is not None and not isinstance(tool_calls, list):
            raise GatewayError(
                INVALID_REQUEST,
                f"messages[{i}].tool_calls must be an array",
                http_status=400,
            )
        messages.append(
            ChatMessage(
                role=role,
                content=content,
                name=name,
                tool_call_id=tool_call_id if isinstance(tool_call_id, str) else None,
                tool_calls=tool_calls,
            )
        )

    model = body.get("model") or "chatgpt"
    if not isinstance(model, str):
        raise GatewayError(INVALID_REQUEST, "model must be a string", http_status=400)

    max_tokens = body.get("max_tokens")
    if max_tokens is None:
        max_tokens = body.get("max_completion_tokens")

    extra = {k: v for k, v in body.items() if k not in _KNOWN_TOP_LEVEL}

    # Phase 2.2: tools / tool_choice are first-class on the request (non-streaming path).
    # Streaming + tools is not implemented yet — still accepted but translation is non-stream only.
    tools = body.get("tools")
    if tools is not None and not isinstance(tools, list):
        raise GatewayError(INVALID_REQUEST, "tools must be an array", http_status=400)
    tool_choice = body.get("tool_choice")

    # Park other agent-oriented fields that remain unused
    for key in ("functions", "function_call", "parallel_tool_calls"):
        if key in body:
            extra.setdefault("unused_fields", {})[key] = "<present>"

    req = ChatCompletionRequest(
        model=model,
        messages=messages,
        stream=bool(body.get("stream", False)),
        temperature=body.get("temperature"),
        max_tokens=max_tokens,
        tools=tools,
        tool_choice=tool_choice,
        extra=extra,
    )
    session_id = validate_session_id(body.get("session_id"))
    force_new = bool(body.get("force_new_session", False))
    return req, session_id, force_new


def create_app(
    provider_service: Optional[ProviderService] = None,
    *,
    tool_translation_enabled: bool = DEFAULT_TOOL_TRANSLATION_ENABLED,
    api_token: Optional[str] = None,
) -> FastAPI:
    app = FastAPI(
        title="UniversalAIBridge",
        description=(
            "OpenAI-compatible local gateway for authorized web AI sessions "
            "(ChatGPT / Gemini / Grok). Thin translation layer: clients own "
            "tools, memory, and execution. Extensions: session_id, force_new_session. "
            "tools=true means UAB protocol translation, not native provider tool APIs. "
            "Streaming+tools is buffered (tool_stream=false)."
        ),
        version="0.1.0",
        contact={"name": "UniversalAIBridge"},
    )
    app.state.provider = provider_service
    app.state.tool_translation_enabled = bool(tool_translation_enabled)
    # Phase 4.1: optional token (None/empty = disabled)
    expected = resolve_api_token(api_token)
    app.state.api_token_required = bool(expected)

    @app.middleware("http")
    async def _auth_middleware(request, call_next):
        return await api_token_middleware(request, call_next, expected)

    @app.get("/health")
    async def health():
        return {"status": "ok", "service": "universal-ai-bridge", "phase": "2.4"}

    @app.get("/v1/models")
    async def list_models():
        from uab.adapters.registry import registry

        enabled = bool(getattr(app.state, "tool_translation_enabled", DEFAULT_TOOL_TRANSLATION_ENABLED))
        models = [
            model_list_entry(name, tool_translation_enabled=enabled)
            for name in registry.list_models()
        ]
        return {"object": "list", "data": models}

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request):
        if app.state.provider is None:
            err = GatewayError(
                "provider_unavailable",
                "Provider service not initialized. Is the UAB daemon running?",
                http_status=503,
            )
            return JSONResponse(status_code=err.http_status, content=err.to_openai_error_body())

        try:
            body = await request.json()
        except Exception:
            err = GatewayError(INVALID_REQUEST, "Invalid JSON body", http_status=400)
            return JSONResponse(status_code=400, content=err.to_openai_error_body())

        try:
            req, session_id, force_new = parse_chat_completion_body(body)
        except GatewayError as exc:
            return JSONResponse(status_code=exc.http_status, content=exc.to_openai_error_body())
        except Exception as exc:
            err = GatewayError(INVALID_REQUEST, f"Invalid request: {exc}", http_status=400)
            return JSONResponse(status_code=400, content=err.to_openai_error_body())

        try:
            result = await app.state.provider.chat_completion(
                req,
                session_id=session_id,
                force_new_session=force_new,
            )
        except GatewayError as exc:
            return JSONResponse(status_code=exc.http_status, content=exc.to_openai_error_body())
        except Exception as exc:
            logger.exception("chat_completions failed")
            err = GatewayError(INTERNAL, str(exc), http_status=500)
            return JSONResponse(status_code=500, content=err.to_openai_error_body())

        if req.stream:
            async def event_generator() -> AsyncIterator[str]:
                try:
                    import json as _json
                    async for chunk in result:
                        data = chunk.model_dump()
                        tcs = getattr(chunk, "_uab_tool_calls", None)
                        if tcs and data.get("choices"):
                            delta = data["choices"][0].setdefault("delta", {})
                            delta["tool_calls"] = tcs
                            data["choices"][0]["finish_reason"] = (
                                getattr(chunk, "_uab_finish_reason", None)
                                or data["choices"][0].get("finish_reason")
                                or "tool_calls"
                            )
                        if data.get("choices"):
                            d = data["choices"][0].get("delta") or {}
                            if d.get("tool_calls") is None:
                                d.pop("tool_calls", None)
                        yield "data: " + _json.dumps(data, ensure_ascii=False) + "\n\n"
                    yield "data: [DONE]\n\n"
                except GatewayError as exc:
                    import json as _json
                    yield "data: " + _json.dumps(exc.to_openai_error_body()) + "\n\n"
                    yield "data: [DONE]\n\n"
                except Exception as exc:
                    logger.exception("stream failed")
                    err = GatewayError(INTERNAL, str(exc), http_status=500)
                    import json as _json
                    yield "data: " + _json.dumps(err.to_openai_error_body()) + "\n\n"
                    yield "data: [DONE]\n\n"

            return StreamingResponse(
                event_generator(),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "X-Accel-Buffering": "no",
                },
            )

        return JSONResponse(content=result.model_dump(exclude_none=True))

    return app


app = create_app()
