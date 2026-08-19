"""Minimal JSON-Schema-ish argument checks before plugin dispatch."""

from __future__ import annotations

from typing import Any, Optional


def validate_arguments(schema: dict[str, Any], arguments: Any) -> Optional[str]:
    """Return error message or None if OK. Shallow object validation only."""
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return "arguments must be an object"
    if not isinstance(schema, dict):
        return None
    props = schema.get("properties") or {}
    required = schema.get("required") or []
    if not isinstance(required, list):
        required = []
    for key in required:
        if key not in arguments:
            return f"missing required argument: {key}"
    if schema.get("additionalProperties") is False:
        for key in arguments:
            if key not in props:
                return f"unexpected argument: {key}"
    for key, val in arguments.items():
        if key not in props:
            continue
        p = props[key]
        if not isinstance(p, dict):
            continue
        t = p.get("type")
        if t == "string" and not isinstance(val, str):
            return f"argument {key} must be string"
        if t == "number" and not isinstance(val, (int, float)):
            return f"argument {key} must be number"
        if t == "integer" and not isinstance(val, int):
            return f"argument {key} must be integer"
        if t == "boolean" and not isinstance(val, bool):
            return f"argument {key} must be boolean"
        if t == "object" and not isinstance(val, dict):
            return f"argument {key} must be object"
        if t == "array" and not isinstance(val, list):
            return f"argument {key} must be array"
    return None
