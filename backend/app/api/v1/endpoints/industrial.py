"""Industrial asset, telemetry, anomaly and recommendation routes."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query, status

from app.api.deps import DbSessionDep, PrincipalDep
from app.models.enums import AnomalyStatus, RecommendationStatus
from app.schemas.industrial import (
    AnomalyCreate,
    AnomalyRead,
    AnomalyUpdate,
    IndustrialTagCreate,
    IndustrialTagRead,
    MachineCreate,
    MachineRead,
    ProductionLineCreate,
    ProductionLineRead,
    RecommendationCreate,
    RecommendationRead,
    RecommendationUpdate,
    SensorAggregateRead,
    SensorReadingCreate,
    SensorReadingRead,
)
from app.services.industrial import IndustrialService

router = APIRouter(tags=["industrial"])


@router.post(
    "/production-lines",
    response_model=ProductionLineRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a production line",
)
async def create_production_line(
    payload: ProductionLineCreate, principal: PrincipalDep, session: DbSessionDep
) -> ProductionLineRead:
    line = await IndustrialService(session).create_line(
        organization_id=principal.organization_id, payload=payload
    )
    return ProductionLineRead.model_validate(line)


@router.get(
    "/production-lines",
    response_model=list[ProductionLineRead],
    summary="List production lines",
)
async def list_production_lines(
    principal: PrincipalDep,
    session: DbSessionDep,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ProductionLineRead]:
    lines = await IndustrialService(session).list_lines(
        organization_id=principal.organization_id, limit=limit, offset=offset
    )
    return [ProductionLineRead.model_validate(item) for item in lines]


@router.post(
    "/machines",
    response_model=MachineRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a machine",
)
async def create_machine(
    payload: MachineCreate, principal: PrincipalDep, session: DbSessionDep
) -> MachineRead:
    machine = await IndustrialService(session).create_machine(
        organization_id=principal.organization_id, payload=payload
    )
    return MachineRead.model_validate(machine)


@router.get("/machines", response_model=list[MachineRead], summary="List machines")
async def list_machines(
    principal: PrincipalDep,
    session: DbSessionDep,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[MachineRead]:
    machines = await IndustrialService(session).list_machines(
        organization_id=principal.organization_id, limit=limit, offset=offset
    )
    return [MachineRead.model_validate(item) for item in machines]


@router.post(
    "/industrial-tags",
    response_model=IndustrialTagRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an industrial tag",
)
async def create_industrial_tag(
    payload: IndustrialTagCreate, principal: PrincipalDep, session: DbSessionDep
) -> IndustrialTagRead:
    tag = await IndustrialService(session).create_tag(
        organization_id=principal.organization_id, payload=payload
    )
    return IndustrialTagRead.model_validate(tag)


@router.get(
    "/industrial-tags",
    response_model=list[IndustrialTagRead],
    summary="List industrial tags",
)
async def list_industrial_tags(
    principal: PrincipalDep,
    session: DbSessionDep,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[IndustrialTagRead]:
    tags = await IndustrialService(session).list_tags(
        organization_id=principal.organization_id, limit=limit, offset=offset
    )
    return [IndustrialTagRead.model_validate(item) for item in tags]


@router.post(
    "/sensor-readings",
    response_model=SensorReadingRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record a sensor reading",
)
async def create_sensor_reading(
    payload: SensorReadingCreate, principal: PrincipalDep, session: DbSessionDep
) -> SensorReadingRead:
    reading = await IndustrialService(session).create_reading(
        organization_id=principal.organization_id, payload=payload
    )
    return SensorReadingRead.model_validate(reading)


@router.get(
    "/industrial-tags/{tag_id}/readings",
    response_model=list[SensorReadingRead],
    summary="List readings for a tag",
)
async def list_sensor_readings(
    tag_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    limit: int = Query(default=500, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> list[SensorReadingRead]:
    readings = await IndustrialService(session).list_readings(
        organization_id=principal.organization_id,
        tag_id=tag_id,
        limit=limit,
        offset=offset,
    )
    return [SensorReadingRead.model_validate(item) for item in readings]


@router.get(
    "/industrial-tags/{tag_id}/aggregate",
    response_model=list[SensorAggregateRead],
    summary="Aggregate readings into fixed time buckets",
)
async def aggregate_sensor_readings(
    tag_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    start: datetime = Query(...),
    end: datetime = Query(...),
    bucket_seconds: int = Query(default=300, ge=60, le=86400),
) -> list[SensorAggregateRead]:
    rows = await IndustrialService(session).aggregate_readings(
        organization_id=principal.organization_id,
        tag_id=tag_id,
        start=start,
        end=end,
        bucket_seconds=bucket_seconds,
    )
    return [SensorAggregateRead(**row) for row in rows]


@router.post(
    "/anomalies",
    response_model=AnomalyRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record an anomaly",
)
async def create_anomaly(
    payload: AnomalyCreate, principal: PrincipalDep, session: DbSessionDep
) -> AnomalyRead:
    anomaly = await IndustrialService(session).create_anomaly(
        organization_id=principal.organization_id, payload=payload
    )
    return AnomalyRead.model_validate(anomaly)


@router.get("/anomalies", response_model=list[AnomalyRead], summary="List anomalies")
async def list_anomalies(
    principal: PrincipalDep,
    session: DbSessionDep,
    status_filter: AnomalyStatus | None = Query(default=None, alias="status"),
    machine_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[AnomalyRead]:
    anomalies = await IndustrialService(session).list_anomalies(
        organization_id=principal.organization_id,
        status=status_filter,
        machine_id=machine_id,
        limit=limit,
        offset=offset,
    )
    return [AnomalyRead.model_validate(item) for item in anomalies]


@router.patch("/anomalies/{anomaly_id}", response_model=AnomalyRead, summary="Update an anomaly")
async def update_anomaly(
    anomaly_id: str,
    payload: AnomalyUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> AnomalyRead:
    anomaly = await IndustrialService(session).update_anomaly(
        organization_id=principal.organization_id,
        anomaly_id=anomaly_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )
    return AnomalyRead.model_validate(anomaly)


@router.post(
    "/recommendations",
    response_model=RecommendationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a recommendation",
)
async def create_recommendation(
    payload: RecommendationCreate, principal: PrincipalDep, session: DbSessionDep
) -> RecommendationRead:
    recommendation = await IndustrialService(session).create_recommendation(
        organization_id=principal.organization_id, payload=payload
    )
    return RecommendationRead.model_validate(recommendation)


@router.get(
    "/recommendations",
    response_model=list[RecommendationRead],
    summary="List recommendations",
)
async def list_recommendations(
    principal: PrincipalDep,
    session: DbSessionDep,
    status_filter: RecommendationStatus | None = Query(default=None, alias="status"),
    machine_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[RecommendationRead]:
    recommendations = await IndustrialService(session).list_recommendations(
        organization_id=principal.organization_id,
        status=status_filter,
        machine_id=machine_id,
        limit=limit,
        offset=offset,
    )
    return [RecommendationRead.model_validate(item) for item in recommendations]


@router.patch(
    "/recommendations/{recommendation_id}",
    response_model=RecommendationRead,
    summary="Update a recommendation",
)
async def update_recommendation(
    recommendation_id: str,
    payload: RecommendationUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> RecommendationRead:
    recommendation = await IndustrialService(session).update_recommendation(
        organization_id=principal.organization_id,
        recommendation_id=recommendation_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )
    return RecommendationRead.model_validate(recommendation)
