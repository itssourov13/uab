"""UAB Plugin SDK — public contract for external plugins.

Plugins provide capabilities; Runtime provides authorization and execution control.
Authors should import only ``uab_plugin_sdk`` — not agent_runtime internals.
"""

from uab_plugin_sdk.context import PluginContext, PluginResult
from uab_plugin_sdk.errors import PluginSDKError, ValidationError
from uab_plugin_sdk.manifest import IsolationMode, PluginManifest
from uab_plugin_sdk.plugin import Plugin
from uab_plugin_sdk.tool import RiskClass, ToolDeclaration
from uab_plugin_sdk.validation import validate_manifest, validate_tool
from uab_plugin_sdk.harness import PluginTestHarness
from uab_plugin_sdk.version import SDK_VERSION

__version__ = SDK_VERSION
__all__ = [
    "SDK_VERSION",
    "IsolationMode",
    "Plugin",
    "PluginContext",
    "PluginManifest",
    "PluginResult",
    "PluginSDKError",
    "RiskClass",
    "ToolDeclaration",
    "ValidationError",
    "validate_manifest",
    "validate_tool",
    "PluginTestHarness",
]
