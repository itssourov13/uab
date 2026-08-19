class PluginSDKError(Exception):
    """Base SDK error."""


class ValidationError(PluginSDKError):
    """Invalid manifest, tool declaration, or plugin contract."""
