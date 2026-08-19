"""Simple adapter registry.

Maps provider name / model name → concrete ProviderAdapter instance.
Future providers register themselves here (or via entry points later).
"""

from __future__ import annotations

from typing import Optional

from uab.adapters.base import ProviderAdapter
from uab.adapters.chatgpt import ChatGPTAdapter
from uab.adapters.gemini import GeminiAdapter
from uab.adapters.grok import GrokAdapter


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, ProviderAdapter] = {}
        self._model_to_provider: dict[str, str] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        for adapter in (ChatGPTAdapter(), GeminiAdapter(), GrokAdapter()):
            self.register(adapter)

    def register(self, adapter: ProviderAdapter) -> None:
        self._adapters[adapter.name] = adapter
        for model in adapter.supported_models:
            self._model_to_provider[model.lower()] = adapter.name

    def get_by_provider(self, provider: str) -> Optional[ProviderAdapter]:
        return self._adapters.get(provider.lower())

    def get_by_model(self, model: str) -> Optional[ProviderAdapter]:
        provider = self._model_to_provider.get(model.lower())
        if provider is None:
            # Fallback: treat the model string itself as a provider name
            return self._adapters.get(model.lower())
        return self._adapters.get(provider)

    def list_providers(self) -> list[str]:
        return sorted(self._adapters.keys())

    def list_models(self) -> list[str]:
        return sorted(self._model_to_provider.keys())


# Module-level singleton for convenience
registry = AdapterRegistry()
