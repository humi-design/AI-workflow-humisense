"""Health and readiness schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ComponentStatus = Literal["ok", "unavailable"]


class ComponentHealth(BaseModel):
    status: ComponentStatus
    latency_ms: float | None = None
    detail: str | None = Field(default=None, description="Non-sensitive diagnostic summary.")


class LivenessResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str
    version: str
    environment: str
    timestamp: datetime
    uptime_seconds: float


class ReadinessResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: str
    timestamp: datetime
    checks: dict[str, ComponentHealth]


class HealthSummaryResponse(ReadinessResponse):
    uptime_seconds: float


class OperationalHealthResponse(ReadinessResponse):
    uptime_seconds: float
    details: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
