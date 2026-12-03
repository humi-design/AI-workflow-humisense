"""Shared API schemas."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ErrorDetail(BaseModel):
    code: str = Field(description="Stable machine-readable error code.")
    message: str = Field(description="Human-readable, client-safe message.")
    details: Any | None = Field(default=None, description="Optional structured details.")
    request_id: str | None = Field(default=None, description="Correlation id for support.")


class ErrorEnvelope(BaseModel):
    error: ErrorDetail


class ServiceInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    version: str
    environment: str
    docs_url: str | None = None


class APIModel(BaseModel):
    """Base for API contracts: ORM-friendly reads, strict writes."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    @model_validator(mode="after")
    def _normalise_datetimes(self) -> APIModel:
        for name, value in self.__dict__.items():
            if isinstance(value, datetime) and value.tzinfo is not None:
                setattr(self, name, value.astimezone(UTC).replace(tzinfo=None))
        return self
