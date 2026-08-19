"""SecretsProvider — resolve references only at plugin boundary (Phase 5.3)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional


class SecretsProvider(ABC):
    @abstractmethod
    async def resolve(self, reference: str) -> str:
        """Return secret value for reference. Never persist the result."""
        ...

    @abstractmethod
    async def exists(self, reference: str) -> bool:
        ...

    async def metadata(self, reference: str) -> dict:
        """Non-secret metadata only (e.g. whether key exists)."""
        return {"exists": await self.exists(reference), "reference": reference}


class InMemorySecretsProvider(SecretsProvider):
    """Test/dev provider. Not for production persistence of secrets."""

    def __init__(self, mapping: Optional[dict[str, str]] = None):
        self._map = dict(mapping or {})

    def put(self, reference: str, value: str) -> None:
        self._map[reference] = value

    async def resolve(self, reference: str) -> str:
        if reference not in self._map:
            raise KeyError(f"secret not found: {reference}")
        return self._map[reference]

    async def exists(self, reference: str) -> bool:
        return reference in self._map


class NullSecretsProvider(SecretsProvider):
    async def resolve(self, reference: str) -> str:
        raise KeyError(f"secret not found: {reference}")

    async def exists(self, reference: str) -> bool:
        return False
