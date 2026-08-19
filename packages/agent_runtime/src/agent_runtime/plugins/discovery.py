"""Plugin discovery / load / enable / register (Phase 6.2).

Operator-controlled. Does not authorize or execute tools.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from typing import Any, Callable, Optional

from agent_runtime.plugins.sdk_adapter import tool_declaration_to_spec
from agent_runtime.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "uab.agent_tools"
RUNTIME_VERSION = "0.5.0"
SDK_VERSION = "0.1.0"


def _parse_ver(v: str) -> tuple[int, ...]:
    parts = []
    for p in str(v).split(".")[:3]:
        try:
            parts.append(int("".join(c for c in p if c.isdigit()) or "0"))
        except ValueError:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def version_gte(a: str, b: str) -> bool:
    return _parse_ver(a) >= _parse_ver(b)


def version_lte(a: str, b: str) -> bool:
    return _parse_ver(a) <= _parse_ver(b)


@dataclass
class PluginConfig:
    """Operator config: explicit allow-list preferred."""

    enabled: list[str] = field(default_factory=list)
    disabled: list[str] = field(default_factory=list)
    # If True and enabled is empty, enable nothing (safe default).
    # If allow_all_discovered is True, enable all compatible except disabled.
    allow_all_discovered: bool = False

    def is_enabled(self, plugin_id: str) -> bool:
        if plugin_id in self.disabled:
            return False
        if self.allow_all_discovered:
            return True
        return plugin_id in self.enabled


@dataclass
class DiscoveryRecord:
    plugin_id: str
    status: str  # discovered|enabled|disabled|incompatible|invalid|import_failed|registered|registration_failed
    version: str = ""
    message: str = ""
    tools: list[str] = field(default_factory=list)


@dataclass
class DiscoveryResult:
    records: list[DiscoveryRecord] = field(default_factory=list)
    registered_tools: list[str] = field(default_factory=list)

    def by_status(self, status: str) -> list[DiscoveryRecord]:
        return [r for r in self.records if r.status == status]


class PluginLoader:
    """Discover entry points → validate → enable filter → register ToolSpecs."""

    def __init__(
        self,
        registry: ToolRegistry,
        config: Optional[PluginConfig] = None,
        *,
        runtime_version: str = RUNTIME_VERSION,
        sdk_version: str = SDK_VERSION,
        entry_point_group: str = ENTRY_POINT_GROUP,
    ):
        self.registry = registry
        self.config = config or PluginConfig()
        self.runtime_version = runtime_version
        self.sdk_version = sdk_version
        self.entry_point_group = entry_point_group
        self._plugins: dict[str, Any] = {}
        self._tool_to_plugin: dict[str, str] = {}

    def _compat(self, manifest: Any) -> Optional[str]:
        if not version_gte(self.sdk_version, manifest.min_sdk_version):
            return f"SDK {self.sdk_version} < min_sdk {manifest.min_sdk_version}"
        if not version_gte(self.runtime_version, manifest.min_runtime_version):
            return f"runtime {self.runtime_version} < min_runtime {manifest.min_runtime_version}"
        if manifest.max_runtime_version and not version_lte(
            self.runtime_version, manifest.max_runtime_version
        ):
            return f"runtime {self.runtime_version} > max_runtime {manifest.max_runtime_version}"
        return None

    def discover_and_register(self) -> DiscoveryResult:
        result = DiscoveryResult()
        seen_plugin_ids: set[str] = set()
        seen_tools: set[str] = set()

        try:
            eps = entry_points()
            selected = (
                eps.select(group=self.entry_point_group)
                if hasattr(eps, "select")
                else eps.get(self.entry_point_group, [])
            )
        except Exception as exc:
            result.records.append(
                DiscoveryRecord(
                    plugin_id="*",
                    status="import_failed",
                    message=f"entry_points error: {exc}",
                )
            )
            return result

        for ep in selected:
            plugin_id = ep.name
            rec = DiscoveryRecord(plugin_id=plugin_id, status="discovered")
            try:
                obj = ep.load()
                plugin = obj() if callable(obj) and not hasattr(obj, "manifest") else obj
                if callable(plugin) and not hasattr(plugin, "manifest"):
                    plugin = plugin()
            except Exception as exc:
                rec.status = "import_failed"
                rec.message = str(exc)[:200]
                result.records.append(rec)
                continue

            try:
                from uab_plugin_sdk.validation import validate_manifest, validate_tools

                manifest = plugin.manifest
                validate_manifest(manifest)
                plugin_id = manifest.plugin_id
                rec.plugin_id = plugin_id
                rec.version = manifest.version
            except Exception as exc:
                rec.status = "invalid"
                rec.message = str(exc)[:200]
                result.records.append(rec)
                continue

            if plugin_id in seen_plugin_ids:
                rec.status = "registration_failed"
                rec.message = "duplicate plugin_id"
                result.records.append(rec)
                continue
            seen_plugin_ids.add(plugin_id)

            reason = self._compat(manifest)
            if reason:
                rec.status = "incompatible"
                rec.message = reason
                result.records.append(rec)
                continue

            if not self.config.is_enabled(plugin_id):
                rec.status = "disabled"
                rec.message = "not in enabled allow-list (or explicitly disabled)"
                result.records.append(rec)
                continue

            rec.status = "enabled"
            try:
                tools = validate_tools(plugin.tools())
            except Exception as exc:
                rec.status = "invalid"
                rec.message = str(exc)[:200]
                result.records.append(rec)
                continue

            # Register tools
            registered = []
            conflict = False
            for decl in tools:
                if decl.name in seen_tools or self.registry.contains(decl.name):
                    rec.status = "registration_failed"
                    rec.message = f"duplicate tool name: {decl.name}"
                    conflict = True
                    break
                try:
                    spec = tool_declaration_to_spec(decl, plugin_id=plugin_id)
                    self.registry.register(spec)
                    seen_tools.add(decl.name)
                    registered.append(decl.name)
                    self._tool_to_plugin[decl.name] = plugin_id
                except Exception as exc:
                    rec.status = "registration_failed"
                    rec.message = str(exc)[:200]
                    conflict = True
                    break

            if conflict:
                # roll back this plugin's tools
                for name in registered:
                    try:
                        self.registry.unregister(name)
                    except Exception:
                        pass
                    self._tool_to_plugin.pop(name, None)
                    seen_tools.discard(name)
                result.records.append(rec)
                continue

            self._plugins[plugin_id] = plugin
            rec.status = "registered"
            rec.tools = registered
            result.registered_tools.extend(registered)
            result.records.append(rec)

        return result

    def bind_executor_plugins(self, executor: Any) -> None:
        """Bind SDK plugins to ToolExecutor via a thin adapter."""
        from agent_runtime.executor.plugin import PluginContext as RCtx
        from agent_runtime.executor.plugin import PluginResult as RResult
        from agent_runtime.executor.plugin import ToolPlugin

        for plugin_id, plugin in self._plugins.items():
            for decl in plugin.tools():
                name = decl.name

                class _Adapter(ToolPlugin):
                    def __init__(self, p, tool_name, pid):
                        self._p = p
                        self._sdk_plugin = p  # for SubprocessRunner IPC
                        self._tool_name = tool_name
                        self._pid = pid

                    @property
                    def plugin_id(self) -> str:
                        return self._pid

                    @property
                    def tool_spec(self):
                        return tool_declaration_to_spec(
                            next(t for t in self._p.tools() if t.name == self._tool_name),
                            plugin_id=self._pid,
                        )

                    async def execute(self, arguments, context: RCtx) -> RResult:
                        from uab_plugin_sdk.context import PluginContext as SCtx

                        sctx = SCtx(
                            task_id=context.task_id,
                            tool_call_id=context.tool_call_id,
                            session_id=context.session_id,
                            resolved_secrets=dict(context.resolved_secrets or {}),
                            metadata=dict(context.metadata or {}),
                        )
                        result = await self._p.execute(self._tool_name, arguments, sctx)
                        if not result.success:
                            raise RuntimeError(result.error or result.error_code or "plugin_error")
                        return RResult(
                            output=result.output,
                            metadata=dict(result.metadata or {}),
                        )

                adapter = _Adapter(plugin, name, plugin_id)
                try:
                    executor.bind_plugin(adapter)
                except ValueError:
                    executor._plugins[name] = adapter

    def policy_visible_tools(self, policy_engine: Any) -> list[str]:
        """Names that may be advertised to Brain (visibility ≠ authorization)."""
        try:
            profile = getattr(policy_engine, "profile", None) or getattr(policy_engine, "_profile", None)
            mode = getattr(profile, "mode", None)
            mode_s = str(mode.value if hasattr(mode, "value") else mode).lower() if mode is not None else ""
            if mode_s == "deny":
                return []
        except Exception:
            pass
        return list(self.registry.list_names())

    def openai_tools_for_brain(self, policy_engine: Any) -> list[dict]:
        names = set(self.policy_visible_tools(policy_engine))
        return [t for t in self.registry.to_openai_tools() if t["function"]["name"] in names]


    def register_sdk_plugin(self, plugin: Any) -> DiscoveryRecord:
        """Register a single in-process SDK Plugin instance (tests / programmatic)."""
        from uab_plugin_sdk.validation import validate_manifest, validate_tools

        rec = DiscoveryRecord(plugin_id="?", status="discovered")
        try:
            manifest = plugin.manifest
            validate_manifest(manifest)
            rec.plugin_id = manifest.plugin_id
            rec.version = manifest.version
        except Exception as exc:
            rec.status = "invalid"
            rec.message = str(exc)[:200]
            return rec

        reason = self._compat(manifest)
        if reason:
            rec.status = "incompatible"
            rec.message = reason
            return rec

        if not self.config.is_enabled(manifest.plugin_id):
            rec.status = "disabled"
            rec.message = "not enabled"
            return rec

        if manifest.plugin_id in self._plugins:
            rec.status = "registration_failed"
            rec.message = "duplicate plugin_id"
            return rec

        try:
            tools = validate_tools(plugin.tools())
        except Exception as exc:
            rec.status = "invalid"
            rec.message = str(exc)[:200]
            return rec

        registered = []
        for decl in tools:
            if self.registry.contains(decl.name):
                for name in registered:
                    try:
                        self.registry.unregister(name)
                    except Exception:
                        pass
                rec.status = "registration_failed"
                rec.message = f"duplicate tool name: {decl.name}"
                return rec
            spec = tool_declaration_to_spec(decl, plugin_id=manifest.plugin_id)
            self.registry.register(spec)
            registered.append(decl.name)
            self._tool_to_plugin[decl.name] = manifest.plugin_id

        self._plugins[manifest.plugin_id] = plugin
        rec.status = "registered"
        rec.tools = registered
        return rec
