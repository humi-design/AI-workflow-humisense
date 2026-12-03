"""ML model contracts."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ModelMetadata(BaseModel):
    name: str
    version: str
    framework: str = "scikit-learn"
    trained_at: datetime | None = None
    metrics: dict[str, float] = Field(default_factory=dict)
    feature_names: list[str] = Field(default_factory=list)


class Predictor(ABC):
    metadata: ModelMetadata

    @abstractmethod
    def predict(self, records: list[dict[str, Any]]) -> list[Any]:
        """Return one prediction per input record, preserving order."""
