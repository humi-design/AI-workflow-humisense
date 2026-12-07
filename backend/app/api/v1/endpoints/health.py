"""Liveness, readiness and aggregate health endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from app.api.deps import SystemServiceDep
from app.schemas.health import (
    HealthSummaryResponse,
    LivenessResponse,
    OperationalHealthResponse,
    ReadinessResponse,
)

router = APIRouter(prefix="/health", tags=["health"])


@router.get(
    "/live",
    response_model=LivenessResponse,
    summary="Liveness probe",
    description="Returns 200 while the process is able to serve requests.",
)
async def liveness(service: SystemServiceDep) -> LivenessResponse:
    return service.liveness()


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness probe",
    description="Checks required dependencies. Returns 503 when a dependency is down.",
    responses={503: {"description": "One or more dependencies are unavailable"}},
)
async def readiness(response: Response, service: SystemServiceDep) -> ReadinessResponse:
    result = await service.readiness()
    if result.status != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result


@router.get(
    "/operations",
    response_model=OperationalHealthResponse,
    summary="Operational health",
    description=(
        "Checks scheduled jobs, connectors, LLM providers and ML models. Returns 503 when degraded."
    ),
    responses={503: {"description": "One or more operational dependencies are unavailable"}},
)
async def operational_health(
    response: Response, service: SystemServiceDep
) -> OperationalHealthResponse:
    result = await service.operational()
    if result.status != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result


@router.get(
    "",
    response_model=HealthSummaryResponse,
    summary="Health summary",
    description="Aggregate health used by dashboards. Returns 503 when degraded.",
    responses={503: {"description": "One or more dependencies are unavailable"}},
)
async def health_summary(response: Response, service: SystemServiceDep) -> HealthSummaryResponse:
    result = await service.summary()
    if result.status != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result
