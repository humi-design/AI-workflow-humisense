"""Industrial asset, telemetry, anomaly and recommendation repositories."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select

from app.models.enums import AnomalyStatus, RecommendationStatus
from app.models.industrial import (
    Anomaly,
    IndustrialTag,
    Machine,
    ProductionLine,
    Recommendation,
    SensorReading,
)
from app.repositories.base import BaseRepository


class ProductionLineRepository(BaseRepository[ProductionLine]):
    model = ProductionLine

    async def get_by_code(self, *, organization_id: str, code: str) -> ProductionLine | None:
        stmt = select(ProductionLine).where(
            self._tenant_clause(organization_id),
            ProductionLine.code == code,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()


class MachineRepository(BaseRepository[Machine]):
    model = Machine

    async def get_by_code(self, *, organization_id: str, code: str) -> Machine | None:
        stmt = select(Machine).where(
            self._tenant_clause(organization_id),
            Machine.code == code,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_for_line(
        self, *, organization_id: str, production_line_id: str
    ) -> list[Machine]:
        stmt = (
            select(Machine)
            .where(
                self._tenant_clause(organization_id),
                Machine.production_line_id == production_line_id,
            )
            .order_by(Machine.name)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class IndustrialTagRepository(BaseRepository[IndustrialTag]):
    model = IndustrialTag

    async def get_by_key(self, *, organization_id: str, tag_key: str) -> IndustrialTag | None:
        stmt = select(IndustrialTag).where(
            self._tenant_clause(organization_id),
            IndustrialTag.tag_key == tag_key,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_for_machine(
        self, *, organization_id: str, machine_id: str
    ) -> list[IndustrialTag]:
        stmt = (
            select(IndustrialTag)
            .where(
                self._tenant_clause(organization_id),
                IndustrialTag.machine_id == machine_id,
            )
            .order_by(IndustrialTag.tag_key)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class SensorReadingRepository(BaseRepository[SensorReading]):
    model = SensorReading

    async def list_for_tag(
        self,
        *,
        organization_id: str,
        tag_id: str,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> list[SensorReading]:
        conditions = [
            self._tenant_clause(organization_id),
            SensorReading.tag_id == tag_id,
        ]
        if start is not None:
            conditions.append(SensorReading.recorded_at >= start)
        if end is not None:
            conditions.append(SensorReading.recorded_at <= end)
        stmt = (
            select(SensorReading)
            .where(*conditions)
            .order_by(SensorReading.recorded_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def aggregate_for_tag(
        self,
        *,
        organization_id: str,
        tag_id: str,
        start: datetime,
        end: datetime,
        bucket_seconds: int,
    ) -> list[tuple[int, int, float | None, float | None, float | None]]:
        bucket = func.floor(func.unix_timestamp(SensorReading.recorded_at) / bucket_seconds)
        stmt = (
            select(
                bucket.label("bucket"),
                func.count(SensorReading.id),
                func.avg(SensorReading.value_float),
                func.min(SensorReading.value_float),
                func.max(SensorReading.value_float),
            )
            .where(
                self._tenant_clause(organization_id),
                SensorReading.tag_id == tag_id,
                SensorReading.recorded_at >= start,
                SensorReading.recorded_at <= end,
                SensorReading.value_float.is_not(None),
            )
            .group_by(bucket)
            .order_by(bucket)
        )
        return [tuple(row) for row in (await self._session.execute(stmt)).all()]


class AnomalyRepository(BaseRepository[Anomaly]):
    model = Anomaly

    async def list_filtered(
        self,
        *,
        organization_id: str,
        status: AnomalyStatus | None = None,
        machine_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Anomaly]:
        conditions = [self._tenant_clause(organization_id)]
        if status is not None:
            conditions.append(Anomaly.status == status)
        if machine_id is not None:
            conditions.append(Anomaly.machine_id == machine_id)
        stmt = (
            select(Anomaly)
            .where(*conditions)
            .order_by(Anomaly.detected_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class RecommendationRepository(BaseRepository[Recommendation]):
    model = Recommendation

    async def list_filtered(
        self,
        *,
        organization_id: str,
        status: RecommendationStatus | None = None,
        machine_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Recommendation]:
        conditions = [self._tenant_clause(organization_id)]
        if status is not None:
            conditions.append(Recommendation.status == status)
        if machine_id is not None:
            conditions.append(Recommendation.machine_id == machine_id)
        stmt = (
            select(Recommendation)
            .where(*conditions)
            .order_by(Recommendation.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())
