"""Validate untrusted parsed tool-call payloads against client tool schemas.

Never executes tools. Never expands the tool list beyond client-provided tools.
"""

from __future__ import annotations

import json
from typing import Any, Optional

from uab.core.tool_models import ParsedToolCall, ToolFunctionSpec
from uab.core.tool_protocol import (
    DEFAULT_MAX_ARGUMENTS_BYTES,
    DEFAULT_MAX_JSON_DEPTH,
    DEFAULT_MAX_PAYLOAD_BYTES,
    DEFAULT_MAX_TOOL_CALLS,
    tools_to_openai_schemas,
)


class ToolValidationError(Exception):
    def __init__(self, code: str, message: str, details: Optional[dict[str, Any]] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


def _json_depth(obj: Any, depth: int = 0) -> int:
    if isinstance(obj, dict):
        if not obj:
            return depth + 1
        return max(_json_depth(v, depth + 1) for v in obj.values())
    if isinstance(obj, list):
        if not obj:
            return depth + 1
        return max(_json_depth(v, depth + 1) for v in obj)
    return depth + 1


def _payload_bytes(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False).encode("utf-8"))


def build_tool_index(tools: list[dict[str, Any]]) -> dict[str, ToolFunctionSpec]:
    specs = tools_to_openai_schemas(tools)
    index: dict[str, ToolFunctionSpec] = {}
    for fn in specs:
        name = fn.get("name")
        if not name or not isinstance(name, str):
            continue
        index[name] = ToolFunctionSpec(
            name=name,
            description=str(fn.get("description") or ""),
            parameters=fn.get("parameters")
            if isinstance(fn.get("parameters"), dict)
            else {"type": "object", "properties": {}},
        )
    return index


def validate_payload_size(obj: Any, *, max_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES) -> None:
    size = _payload_bytes(obj)
    if size > max_bytes:
        raise ToolValidationError(
            "payload_too_large",
            f"Tool-call payload exceeds limit ({size} > {max_bytes} bytes)",
            {"size": size, "max_bytes": max_bytes},
        )


def validate_depth(obj: Any, *, max_depth: int = DEFAULT_MAX_JSON_DEPTH) -> None:
    d = _json_depth(obj)
    if d > max_depth:
        raise ToolValidationError(
            "depth_exceeded",
            f"JSON nesting depth {d} exceeds limit {max_depth}",
            {"depth": d, "max_depth": max_depth},
        )


def _check_type(value: Any, expected: str) -> bool:
    mapping = {
        "string": str,
        "number": (int, float),
        "integer": int,
        "boolean": bool,
        "object": dict,
        "array": list,
        "null": type(None),
    }
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    py = mapping.get(expected)
    if py is None:
        return True  # unknown type keyword — do not fail closed on exotic schemas
    return isinstance(value, py)


def validate_against_json_schema(instance: Any, schema: dict[str, Any], path: str = "$") -> None:
    """Minimal JSON-Schema subset validator (type, properties, required, additionalProperties)."""
    if not isinstance(schema, dict):
        return

    if "type" in schema:
        types = schema["type"]
        type_list = types if isinstance(types, list) else [types]
        if not any(_check_type(instance, t) for t in type_list if isinstance(t, str)):
            raise ToolValidationError(
                "invalid_argument_type",
                f"Type mismatch at {path}: expected {types}",
                {"path": path, "expected": types},
            )

    if schema.get("type") == "object" or "properties" in schema:
        if not isinstance(instance, dict):
            if "type" in schema:
                return  # already handled
            raise ToolValidationError(
                "invalid_argument_type",
                f"Expected object at {path}",
                {"path": path},
            )
        props = schema.get("properties") or {}
        required = schema.get("required") or []
        for req in required:
            if req not in instance:
                raise ToolValidationError(
                    "missing_required_argument",
                    f"Missing required argument '{req}' at {path}",
                    {"path": path, "required": req},
                )
        additional = schema.get("additionalProperties", True)
        for key, val in instance.items():
            if key in props and isinstance(props[key], dict):
                validate_against_json_schema(val, props[key], f"{path}.{key}")
            elif additional is False:
                raise ToolValidationError(
                    "extra_argument",
                    f"Unexpected argument '{key}' at {path}",
                    {"path": path, "key": key},
                )

    if schema.get("type") == "array" and isinstance(instance, list):
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for i, item in enumerate(instance):
                validate_against_json_schema(item, item_schema, f"{path}[{i}]")


def validate_tool_calls_document(
    doc: Any,
    client_tools: list[dict[str, Any]],
    *,
    max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES,
    max_arguments_bytes: int = DEFAULT_MAX_ARGUMENTS_BYTES,
    max_depth: int = DEFAULT_MAX_JSON_DEPTH,
    max_tool_calls: int = DEFAULT_MAX_TOOL_CALLS,
    additional_properties: bool = True,
) -> list[ParsedToolCall]:
    """Validate a parsed JSON document ``{"tool_calls":[...]}`` against client tools."""
    validate_payload_size(doc, max_bytes=max_payload_bytes)
    validate_depth(doc, max_depth=max_depth)

    if not isinstance(doc, dict):
        raise ToolValidationError("invalid_shape", "Root JSON must be an object")

    raw_calls = doc.get("tool_calls")
    if not isinstance(raw_calls, list):
        raise ToolValidationError(
            "invalid_shape",
            'Root must contain a "tool_calls" array',
        )

    if len(raw_calls) == 0:
        raise ToolValidationError("empty_tool_calls", "tool_calls array is empty")

    if len(raw_calls) > max_tool_calls:
        raise ToolValidationError(
            "too_many_tool_calls",
            f"At most {max_tool_calls} tool calls allowed",
            {"count": len(raw_calls)},
        )

    index = build_tool_index(client_tools)
    if not index:
        raise ToolValidationError(
            "empty_tool_list",
            "Client provided no tools; model cannot request tool calls",
        )

    seen_ids: set[str] = set()
    result: list[ParsedToolCall] = []

    for i, item in enumerate(raw_calls):
        if not isinstance(item, dict):
            raise ToolValidationError(
                "invalid_shape",
                f"tool_calls[{i}] must be an object",
            )
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ToolValidationError(
                "missing_name",
                f"tool_calls[{i}] missing string name",
            )
        if name not in index:
            raise ToolValidationError(
                "unknown_tool",
                f"Tool '{name}' is not in the client-provided tool list",
                {"name": name, "allowed": sorted(index.keys())},
            )

        args = item.get("arguments", {})
        if args is None:
            args = {}
        if not isinstance(args, dict):
            raise ToolValidationError(
                "invalid_arguments_type",
                f"tool_calls[{i}].arguments must be an object",
            )

        args_size = _payload_bytes(args)
        if args_size > max_arguments_bytes:
            raise ToolValidationError(
                "arguments_too_large",
                f"Arguments for '{name}' exceed limit ({args_size} > {max_arguments_bytes})",
            )

        schema = dict(index[name].parameters or {})
        if additional_properties is False and "additionalProperties" not in schema:
            schema = {**schema, "additionalProperties": False}
        validate_against_json_schema(args, schema, path=f"$.tool_calls[{i}].arguments")

        call_id = item.get("id")
        if call_id is not None:
            if not isinstance(call_id, str) or not call_id.strip():
                raise ToolValidationError(
                    "invalid_id",
                    f"tool_calls[{i}].id must be a non-empty string when present",
                )
            if call_id in seen_ids:
                raise ToolValidationError(
                    "duplicate_id",
                    f"Duplicate tool call id '{call_id}'",
                )
            seen_ids.add(call_id)

        result.append(ParsedToolCall(name=name, arguments=args, id=call_id if isinstance(call_id, str) else None))

    return result
