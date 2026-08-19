"""ToolExecutor — policy-gated plugin dispatch (Phase 4.8)."""

from __future__ import annotations

import asyncio
import time
from typing import Any, Optional

from agent_runtime.executor.plugin import PluginContext, ToolPlugin
from agent_runtime.executor.result import ToolResult, ToolResultCode, ToolResultStatus
from agent_runtime.executor.validate import validate_arguments
from agent_runtime.policy.decision import DecisionCode, DecisionKind
from agent_runtime.policy.engine import PolicyEngine, TaskPolicyContext
from agent_runtime.tools.registry import ToolRegistry
from agent_runtime.secrets.provider import NullSecretsProvider, SecretsProvider
from agent_runtime.secrets.redactor import SecretRedactor
from agent_runtime.isolation import IsolationMode, IsolationProfile
from agent_runtime.runners import get_runner


class ToolExecutor:
    """
    Execution boundary. Never bypasses PolicyEngine.
    Does not plan, loop, or call the LLM.
    """

    def __init__(
        self,
        registry: ToolRegistry,
        policy: PolicyEngine,
        plugins: Optional[dict[str, ToolPlugin]] = None,
        secrets_provider: Optional[SecretsProvider] = None,
    ):
        self.registry = registry
        self.policy = policy
        # tool_name -> plugin
        self._plugins: dict[str, ToolPlugin] = dict(plugins or {})
        self.secrets_provider: SecretsProvider = secrets_provider or NullSecretsProvider()
        self.default_isolation = IsolationProfile.default()

    def bind_plugin(self, plugin: ToolPlugin) -> None:
        """Register implementation for plugin.tool_spec.name (spec must already be in registry)."""
        name = plugin.tool_spec.name
        if not self.registry.contains(name):
            # Allow binding only after declaration is registered
            raise ValueError(f"ToolSpec not in registry: {name}")
        self._plugins[name] = plugin

    async def execute(
        self,
        *,
        tool_name: str,
        arguments: Optional[dict[str, Any]] = None,
        tool_call_id: str = "",
        task_context: Optional[TaskPolicyContext] = None,
        task_id: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> ToolResult:
        start = time.perf_counter()
        arguments = arguments if isinstance(arguments, dict) else {}
        tid = tool_call_id or f"call_{tool_name}"

        # Policy first (also covers unknown tools via registry inside policy)
        decision = self.policy.evaluate(tool_name, arguments, task=task_context)
        elapsed = lambda: (time.perf_counter() - start) * 1000.0

        if decision.decision == DecisionKind.DENIED:
            return ToolResult(
                tool_call_id=tid,
                tool_name=tool_name,
                status=ToolResultStatus.DENIED,
                error_code=decision.code.value,
                error_message=decision.reason,
                duration_ms=elapsed(),
                metadata={"policy_id": decision.policy_id},
            )

        if decision.decision == DecisionKind.APPROVAL_REQUIRED:
            return ToolResult(
                tool_call_id=tid,
                tool_name=tool_name,
                status=ToolResultStatus.APPROVAL_REQUIRED,
                error_code=ToolResultCode.APPROVAL_REQUIRED.value,
                error_message=decision.reason,
                duration_ms=elapsed(),
                metadata={"policy_id": decision.policy_id},
            )

        # Allowed — validate args
        spec = self.registry.get(tool_name)
        if spec is None:
            return ToolResult(
                tool_call_id=tid,
                tool_name=tool_name,
                status=ToolResultStatus.DENIED,
                error_code=ToolResultCode.UNKNOWN_TOOL.value,
                error_message="Tool not registered",
                duration_ms=elapsed(),
            )

        err = validate_arguments(spec.parameters, arguments)
        if err:
            return ToolResult(
                tool_call_id=tid,
                tool_name=tool_name,
                status=ToolResultStatus.ERROR,
                error_code=ToolResultCode.INVALID_ARGUMENTS.value,
                error_message=err,
                duration_ms=elapsed(),
            )

        plugin = self._plugins.get(tool_name)
        if plugin is None:
            return ToolResult(
                tool_call_id=tid,
                tool_name=tool_name,
                status=ToolResultStatus.ERROR,
                error_code=ToolResultCode.PLUGIN_NOT_FOUND.value,
                error_message=f"No plugin bound for tool {tool_name}",
                duration_ms=elapsed(),
            )

        resolved: dict[str, str] = {}
        redactor = SecretRedactor()
        # task secrets: metadata["secrets"] = {"name": {"secret_ref": "..."}}
        # Only resolved here, never returned in ToolResult
        try:
            from agent_runtime.tasks.store import TaskStore  # type: ignore
        except Exception:
            pass
        # optional secrets map passed via arguments._secret_refs or executor helper
        secret_refs = {}
        if isinstance(arguments, dict):
            secret_refs = dict(arguments.pop("_secret_refs", {}) or {})
        for name, ref in secret_refs.items():
            try:
                val = await self.secrets_provider.resolve(str(ref))
                resolved[name] = val
                redactor.register(val)
            except Exception:
                return ToolResult(
                    tool_call_id=tid,
                    tool_name=tool_name,
                    status=ToolResultStatus.ERROR,
                    error_code="secret_resolution_failed",
                    error_message="Unable to resolve required secret",
                    duration_ms=elapsed(),
                )

        ctx = PluginContext(
            task_id=task_id,
            session_id=session_id,
            tool_call_id=tid,
            resolved_secrets=resolved,
        )
        timeout = float(spec.default_timeout_s or 60.0)
        # Isolation: metadata from plugin if present, else default in_process
        mode = self.default_isolation.mode
        iso = getattr(plugin, "isolation_mode", None)
        if iso is not None:
            mode = iso if isinstance(iso, IsolationMode) else IsolationMode(str(iso))
        runner = get_runner(mode)
        out: ToolResult
        try:
            try:
                result = await runner.run(
                    plugin,
                    tool_name=tool_name,
                    arguments=arguments if isinstance(arguments, dict) else {},
                    context=ctx,
                    timeout_s=timeout,
                )
            except asyncio.TimeoutError:
                out = ToolResult(
                    tool_call_id=tid,
                    tool_name=tool_name,
                    status=ToolResultStatus.TIMEOUT,
                    error_code=ToolResultCode.PLUGIN_TIMEOUT.value,
                    error_message=f"Plugin timed out after {timeout}s",
                    duration_ms=elapsed(),
                )
            except Exception as exc:
                msg = redactor.redact_text(str(exc)[:300])
                code = ToolResultCode.PLUGIN_ERROR.value
                low = msg.lower()
                if "unsupported_isolation" in low:
                    code = "unsupported_isolation"
                elif "protocol_error" in low:
                    code = "protocol_error"
                elif "process_start_failed" in low:
                    code = "process_start_failed"
                elif "process_crashed" in low:
                    code = "process_crashed"
                elif "output_limit" in low:
                    code = "output_limit_exceeded"
                out = ToolResult(
                    tool_call_id=tid,
                    tool_name=tool_name,
                    status=ToolResultStatus.ERROR,
                    error_code=code,
                    error_message=msg,
                    duration_ms=elapsed(),
                )
            else:
                out = ToolResult(
                    tool_call_id=tid,
                    tool_name=tool_name,
                    status=ToolResultStatus.SUCCESS,
                    output=result.output,
                    duration_ms=elapsed(),
                    metadata=dict(result.metadata or {}),
                )
        finally:
            resolved.clear()
            ctx.resolved_secrets.clear()
        return out
