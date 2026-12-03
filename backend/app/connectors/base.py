"""Connector contracts.

Connectors translate between an industrial source system and Humisense. They
are organization-scoped: every operation carries an explicit context.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum

from pydantic import BaseModel, Field


class ConnectorCapability(StrEnum):
    READ = "read"
    WRITE = "write"
    STREAM = "stream"


class ConnectorContext(BaseModel):
    organization_id: str = Field(min_length=1)
    correlation_id: str | None = None


class Connector(ABC):
    name: str
    capabilities: frozenset[ConnectorCapability]

    @abstractmethod
    async def health(self, context: ConnectorContext) -> bool:
        """Return whether the upstream system is reachable."""

    @abstractmethod
    async def read(self, context: ConnectorContext, query: dict) -> list[dict]:
        """Read a bounded batch of records from the source system."""


class ConnectorRegistry:
    """In-memory registry populated at startup by connector modules."""

    def __init__(self) -> None:
        self._connectors: dict[str, Connector] = {}

    def register(self, connector: Connector) -> None:
        if connector.name in self._connectors:
            raise ValueError(f"Connector already registered: {connector.name}")
        self._connectors[connector.name] = connector

    def get(self, name: str) -> Connector | None:
        return self._connectors.get(name)

    def names(self) -> list[str]:
        return sorted(self._connectors)
