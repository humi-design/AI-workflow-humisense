"""Memory contracts: every record is organization-scoped."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field


class MemoryRecord(BaseModel):
    organization_id: str = Field(min_length=1)
    namespace: str
    key: str
    value: dict[str, Any]
    embedding: list[float] | None = None


class MemoryStore(ABC):
    @abstractmethod
    async def put(self, record: MemoryRecord) -> None:
        """Create or replace a memory record."""

    @abstractmethod
    async def get(self, *, organization_id: str, namespace: str, key: str) -> MemoryRecord | None:
        """Read one record inside an organization."""

    @abstractmethod
    async def search(
        self, *, organization_id: str, namespace: str, query: str, limit: int = 10
    ) -> list[MemoryRecord]:
        """Search records inside one organization."""
