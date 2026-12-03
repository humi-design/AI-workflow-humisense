"""Shared API schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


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
