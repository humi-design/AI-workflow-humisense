"""Industrial asset, telemetry, anomaly and recommendation services."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models.enums import AnomalyStatus, RecommendationStatus
from app.models.industrial import (
    Anomaly,
    IndustrialTag,
    Machine,
    ProductionLine,
    Recommendation,
    SensorReading,
)
from app.repositories.base import utcnow
from app.repositories.industrial import (
    AnomalyRepository,
    IndustrialTagRepository,
    MachineRepository,
    ProductionLineRepository,
    RecommendationRepository,
    SensorReadingRepository,
)
from app.schemas.industrial import (
    AnomalyCreate,
    AnomalyUpdate,
    IndustrialTagCreate,
    MachineCreate,
    ProductionLineCreate,
    RecommendationCreate,
    RecommendationUpdate,
    SensorReadingCreate,
)
from app.services.validation import (
    require_ai_execution,
    require_anomaly,
    require_machine,
    require_production_line,
    require_sensor_reading,
    require_tag,
    require_user,
    require_work_item,
)


class IndustrialService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.lines = ProductionLineRepository(session)
        self.machines = MachineRepository(session)
        self.tags = IndustrialTagRepository(session)
        self.readings = SensorReadingRepository(session)
        self.anomalies = AnomalyRepository(session)
        self.recommendations = RecommendationRepository(session)

    async def create_line(
        self, *, organization_id: str, payload: ProductionLineCreate
    ) -> ProductionLine:
        return await self.lines.add(
            ProductionLine(organization_id=organization_id, **payload.model_dump())
        )

    async def list_lines(
        self, *, organization_id: str, limit: int = 100, offset: int = 0
    ) -> list[ProductionLine]:
        return await self.lines.list(organization_id=organization_id, limit=limit, offset=offset)

    async def create_machine(self, *, organization_id: str, payload: MachineCreate) -> Machine:
        await require_production_line(
            self.session,
            organization_id=organization_id,
            line_id=payload.production_line_id,
        )
        return await self.machines.add(
            Machine(organization_id=organization_id, **payload.model_dump())
        )

    async def list_machines(
        self, *, organization_id: str, limit: int = 100, offset: int = 0
    ) -> list[Machine]:
        return await self.machines.list(organization_id=organization_id, limit=limit, offset=offset)

    async def create_tag(
        self, *, organization_id: str, payload: IndustrialTagCreate
    ) -> IndustrialTag:
        await require_machine(
            self.session,
            organization_id=organization_id,
            machine_id=payload.machine_id,
        )
        await require_production_line(
            self.session,
            organization_id=organization_id,
            line_id=payload.production_line_id,
        )
        return await self.tags.add(
            IndustrialTag(organization_id=organization_id, **payload.model_dump())
        )

    async def list_tags(
        self, *, organization_id: str, limit: int = 200, offset: int = 0
    ) -> list[IndustrialTag]:
        return await self.tags.list(organization_id=organization_id, limit=limit, offset=offset)

    async def create_reading(
        self, *, organization_id: str, payload: SensorReadingCreate
    ) -> SensorReading:
        await require_tag(self.session, organization_id=organization_id, tag_id=payload.tag_id)
        values = payload.model_dump()
        values["ingested_at"] = utcnow()
        return await self.readings.add(SensorReading(organization_id=organization_id, **values))

    async def list_readings(
        self, *, organization_id: str, tag_id: str, limit: int = 500, offset: int = 0
    ) -> list[SensorReading]:
        await require_tag(self.session, organization_id=organization_id, tag_id=tag_id)
        return await self.readings.list_for_tag(
            organization_id=organization_id,
            tag_id=tag_id,
            limit=limit,
            offset=offset,
        )

    async def aggregate_readings(
        self,
        *,
        organization_id: str,
        tag_id: str,
        start: datetime,
        end: datetime,
        bucket_seconds: int,
    ) -> list[dict[str, Any]]:
        await require_tag(self.session, organization_id=organization_id, tag_id=tag_id)
        rows = await self.readings.aggregate_for_tag(
            organization_id=organization_id,
            tag_id=tag_id,
            start=start,
            end=end,
            bucket_seconds=bucket_seconds,
        )
        return [
            {
                "bucket_start": datetime.fromtimestamp(int(bucket), tz=UTC).replace(tzinfo=None),
                "count": int(count),
                "avg_value": float(avg) if avg is not None else None,
                "min_value": float(low) if low is not None else None,
                "max_value": float(high) if high is not None else None,
            }
            for bucket, count, avg, low, high in rows
        ]

    async def create_anomaly(self, *, organization_id: str, payload: AnomalyCreate) -> Anomaly:
        await require_tag(self.session, organization_id=organization_id, tag_id=payload.tag_id)
        await require_machine(
            self.session,
            organization_id=organization_id,
            machine_id=payload.machine_id,
        )
        await require_sensor_reading(
            self.session,
            organization_id=organization_id,
            reading_id=payload.sensor_reading_id,
        )
        values = payload.model_dump()
        if values.get("detected_at") is None:
            values["detected_at"] = utcnow()
        return await self.anomalies.add(Anomaly(organization_id=organization_id, **values))

    async def list_anomalies(
        self,
        *,
        organization_id: str,
        status: AnomalyStatus | None = None,
        machine_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Anomaly]:
        return await self.anomalies.list_filtered(
            organization_id=organization_id,
            status=status,
            machine_id=machine_id,
            limit=limit,
            offset=offset,
        )

    async def update_anomaly(
        self,
        *,
        organization_id: str,
        anomaly_id: str,
        payload: AnomalyUpdate,
        actor_user_id: str,
    ) -> Anomaly:
        anomaly = await self.anomalies.get(organization_id=organization_id, entity_id=anomaly_id)
        if anomaly is None:
            raise NotFoundError("The anomaly was not found.")
        await require_user(self.session, organization_id=organization_id, user_id=actor_user_id)
        values = payload.model_dump(exclude_unset=True)
        if values.get("status") in {AnomalyStatus.RESOLVED, AnomalyStatus.DISMISSED}:
            anomaly.resolved_at = utcnow()
            anomaly.resolved_by_user_id = actor_user_id
        elif "status" in values:
            anomaly.resolved_at = None
            anomaly.resolved_by_user_id = None
        return await self.anomalies.update(anomaly, values)

    async def create_recommendation(
        self, *, organization_id: str, payload: RecommendationCreate
    ) -> Recommendation:
        await require_anomaly(
            self.session,
            organization_id=organization_id,
            anomaly_id=payload.anomaly_id,
        )
        await require_machine(
            self.session,
            organization_id=organization_id,
            machine_id=payload.machine_id,
        )
        await require_work_item(
            self.session,
            organization_id=organization_id,
            work_item_id=payload.work_item_id,
        )
        await require_ai_execution(
            self.session,
            organization_id=organization_id,
            execution_id=payload.ai_execution_id,
        )
        return await self.recommendations.add(
            Recommendation(organization_id=organization_id, **payload.model_dump())
        )

    async def list_recommendations(
        self,
        *,
        organization_id: str,
        status: RecommendationStatus | None = None,
        machine_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Recommendation]:
        return await self.recommendations.list_filtered(
            organization_id=organization_id,
            status=status,
            machine_id=machine_id,
            limit=limit,
            offset=offset,
        )

    async def update_recommendation(
        self,
        *,
        organization_id: str,
        recommendation_id: str,
        payload: RecommendationUpdate,
        actor_user_id: str,
    ) -> Recommendation:
        recommendation = await self.recommendations.get(
            organization_id=organization_id, entity_id=recommendation_id
        )
        if recommendation is None:
            raise NotFoundError("The recommendation was not found.")
        await require_user(self.session, organization_id=organization_id, user_id=actor_user_id)
        values = payload.model_dump(exclude_unset=True)
        if values.get("status") == RecommendationStatus.ACCEPTED:
            recommendation.accepted_at = utcnow()
            recommendation.accepted_by_user_id = actor_user_id
        elif "status" in values:
            recommendation.accepted_at = None
            recommendation.accepted_by_user_id = None
        return await self.recommendations.update(recommendation, values)
