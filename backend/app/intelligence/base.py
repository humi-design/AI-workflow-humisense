"""Intelligence engine contracts."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field


class Insight(BaseModel):
    key: str
    title: str
    summary: str
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: list[str] = Field(default_factory=list)


class IntelligenceEngine(ABC):
    name: str

    @abstractmethod
    async def analyze(
        self, *, organization_id: str, context: dict[str, Any]
    ) -> list[Insight]:
        """Produce insights for one organization from the supplied context."""
