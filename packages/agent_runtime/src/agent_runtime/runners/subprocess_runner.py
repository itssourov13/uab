"""Subprocess PluginRunner with versioned JSON IPC (Phase 6.3).

Not a full security sandbox — process boundary + timeout/limits only.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from agent_runtime.executor.plugin import PluginContext, PluginResult, ToolPlugin
from agent_runtime.isolation import IsolationMode
from agent_runtime.runners.base import PluginRunner

PROTOCOL_VERSION = 1
MAX_RESPONSE_BYTES = 512_000

# Worker script embedded — runs one request from stdin, writes JSON to stdout
_WORKER_CODE = r'''
import asyncio, json, sys, importlib

PROTOCOL_VERSION = 1

async def main():
    raw = sys.stdin.read()
    try:
        req = json.loads(raw)
    except Exception as e:
        json.dump({"protocol_version": PROTOCOL_VERSION, "success": False, "error": "protocol_error", "message": str(e)[:200]}, sys.stdout)
        return
    if req.get("protocol_version") != PROTOCOL_VERSION:
        json.dump({"protocol_version": PROTOCOL_VERSION, "success": False, "error": "protocol_error", "message": "version mismatch"}, sys.stdout)
        return
    mod_name = req.get("module")
    cls_name = req.get("class")
    tool_name = req.get("tool_name")
    arguments = req.get("arguments") or {}
    ctx_data = req.get("context") or {}
    try:
        mod = importlib.import_module(mod_name)
        cls = getattr(mod, cls_name)
        plugin = cls() if callable(cls) else cls
        # SDK Plugin path
        if hasattr(plugin, "execute") and hasattr(plugin, "tools"):
            from uab_plugin_sdk.context import PluginContext
            ctx = PluginContext(
                task_id=ctx_data.get("task_id"),
                tool_call_id=ctx_data.get("tool_call_id") or "",
                session_id=ctx_data.get("session_id"),
                resolved_secrets=dict(ctx_data.get("resolved_secrets") or {}),
            )
            if hasattr(plugin, "manifest"):
                result = await plugin.execute(tool_name, arguments, ctx)
                out = {
                    "protocol_version": PROTOCOL_VERSION,
                    "success": bool(getattr(result, "success", True)),
                    "output": getattr(result, "output", None),
                    "error": getattr(result, "error", None),
                    "error_code": getattr(result, "error_code", None),
                    "metadata": dict(getattr(result, "metadata", None) or {}),
                }
            else:
                # Runtime ToolPlugin-style
                from agent_runtime.executor.plugin import PluginContext as RCtx
                rctx = RCtx(
                    task_id=ctx_data.get("task_id"),
                    tool_call_id=ctx_data.get("tool_call_id") or "",
                    session_id=ctx_data.get("session_id"),
                    resolved_secrets=dict(ctx_data.get("resolved_secrets") or {}),
                )
                result = await plugin.execute(arguments, rctx)
                out = {
                    "protocol_version": PROTOCOL_VERSION,
                    "success": True,
                    "output": getattr(result, "output", None),
                    "metadata": dict(getattr(result, "metadata", None) or {}),
                }
            json.dump(out, sys.stdout)
        else:
            json.dump({"protocol_version": PROTOCOL_VERSION, "success": False, "error": "invalid_result", "message": "not a plugin"}, sys.stdout)
    except Exception as e:
        json.dump({"protocol_version": PROTOCOL_VERSION, "success": False, "error": "process_crashed", "message": str(e)[:300]}, sys.stdout)

asyncio.run(main())
'''


class SubprocessRunner(PluginRunner):
    mode = IsolationMode.SUBPROCESS

    def __init__(self, *, max_response_bytes: int = MAX_RESPONSE_BYTES):
        self.max_response_bytes = max_response_bytes

    async def run(
        self,
        plugin: ToolPlugin,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        context: PluginContext,
        timeout_s: float,
    ) -> PluginResult:
        target = getattr(plugin, "_sdk_plugin", None) or plugin
        mod = target.__class__.__module__
        cls = target.__class__.__name__
        # Do not put secrets into logs; pass only in IPC payload for this process
        req = {
            "protocol_version": PROTOCOL_VERSION,
            "module": mod,
            "class": cls,
            "tool_name": tool_name,
            "arguments": arguments,
            "context": {
                "task_id": context.task_id,
                "tool_call_id": context.tool_call_id,
                "session_id": context.session_id,
                "resolved_secrets": dict(context.resolved_secrets or {}),
            },
        }
        payload = json.dumps(req).encode("utf-8")
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-c",
                _WORKER_CODE,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except Exception as exc:
            raise RuntimeError(f"process_start_failed:{exc}") from exc

        try:
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(payload),
                timeout=timeout_s,
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise TimeoutError(f"subprocess timed out after {timeout_s}s")

        if len(stdout) > self.max_response_bytes:
            raise RuntimeError("output_limit_exceeded")

        if proc.returncode not in (0, None) and not stdout:
            raise RuntimeError(f"process_crashed:exit={proc.returncode}")

        try:
            data = json.loads(stdout.decode("utf-8") or "{}")
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"protocol_error:malformed:{exc}") from exc

        if data.get("protocol_version") != PROTOCOL_VERSION:
            raise RuntimeError("protocol_error:version_mismatch")

        if not data.get("success", False):
            code = data.get("error") or "invalid_result"
            msg = data.get("message") or code
            raise RuntimeError(f"{code}:{msg}")

        return PluginResult(
            output=data.get("output"),
            metadata=dict(data.get("metadata") or {}),
        )
