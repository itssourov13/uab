"""Opt-in terminal/process plugin — argv list only (no shell interpolation)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any, Optional

from agent_runtime.executor.plugin import PluginContext, PluginResult, ToolPlugin
from agent_runtime.tools.spec import RiskClass, ToolSpec

# Conservative env allow-list
_ENV_ALLOW = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TERM",
        "TMPDIR",
        "TMP",
        "TEMP",
    }
)


class TerminalExecPlugin(ToolPlugin):
    """Execute argv without shell. Requires process:exec + PolicyEngine allow."""

    def __init__(
        self,
        *,
        allowed_roots: Optional[list[str]] = None,
        max_output_bytes: int = 64_000,
        default_timeout_s: float = 30.0,
    ):
        self.allowed_roots = [str(Path(r).resolve()) for r in (allowed_roots or [os.getcwd()])]
        self.max_output_bytes = max_output_bytes
        self._default_timeout = default_timeout_s

    @property
    def plugin_id(self) -> str:
        return "stdlib.terminal_exec"

    @property
    def tool_spec(self) -> ToolSpec:
        return ToolSpec.create(
            "terminal_exec",
            description=(
                "Run a process with an argv list (no shell). "
                "Requires process:exec permission and policy allow."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "argv": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Executable and arguments (no shell)",
                    },
                    "cwd": {"type": "string"},
                    "timeout_s": {"type": "number"},
                },
                "required": ["argv"],
            },
            risk_class=RiskClass.EXEC,
            permissions=["process:exec"],
            plugin_id=self.plugin_id,
            default_timeout_s=self._default_timeout,
        )

    def _filter_env(self) -> dict[str, str]:
        return {k: v for k, v in os.environ.items() if k in _ENV_ALLOW}

    def _validate_cwd(self, cwd: Optional[str]) -> str:
        path = Path(cwd or self.allowed_roots[0]).resolve()
        allowed = False
        for root in self.allowed_roots:
            try:
                path.relative_to(root)
                allowed = True
                break
            except ValueError:
                continue
        if not allowed:
            raise PermissionError(f"cwd outside allowed roots: {path}")
        if not path.is_dir():
            raise FileNotFoundError(f"cwd not a directory: {path}")
        return str(path)

    async def execute(self, arguments: dict[str, Any], context: PluginContext) -> PluginResult:
        argv = arguments.get("argv")
        if not isinstance(argv, list) or not argv or not all(isinstance(x, str) for x in argv):
            raise ValueError("argv must be a non-empty list of strings")
        # Reject shell metacharacters in executable path only as soft guidance —
        # primary safety is no shell=True.
        cwd = self._validate_cwd(arguments.get("cwd"))
        timeout = float(arguments.get("timeout_s") or self._default_timeout)
        env = self._filter_env()

        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=cwd,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise TimeoutError(f"process timed out after {timeout}s")

        def _clip(b: bytes) -> str:
            text = b.decode("utf-8", errors="replace")
            if len(text) > self.max_output_bytes:
                return text[: self.max_output_bytes] + "\n…[truncated]"
            return text

        return PluginResult(
            output={
                "exit_code": proc.returncode,
                "stdout": _clip(stdout_b or b""),
                "stderr": _clip(stderr_b or b""),
                "argv": argv,
                "cwd": cwd,
            },
            metadata={"plugin_id": self.plugin_id},
        )
