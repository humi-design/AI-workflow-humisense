"""Organization-scoped repositories for production intelligence."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_, func, select

from app.models.industrial import SensorReading
from app.models.production import (
    DowntimeEvent,
    IndustrialAlert,
    IndustrialAlertRule,
    ProductionReport,
    ProductionTarget,
)
from app.repositories.base import BaseRepository


class ProductionTelemetryRepository:
    def __init__(self, session) -> None:
        self._session = session

    @staticmethod
    def _tenant(organization_id: str):
        if not organization_id:
            raise ValueError("organization_id is required for every repository call")
        return SensorReading.organization_id == organization_id

    async def latest_readings(
        self,
        *,
        organization_id: str,
        tag_ids: list[str],
        at_or_before: datetime | None = None,
    ) -> list[SensorReading]:
        if not tag_ids:
            return []
        conditions = [self._tenant(organization_id), SensorReading.tag_id.in_(tag_ids)]
        if at_or_before is not None:
            conditions.append(SensorReading.recorded_at <= at_or_before)
        latest = (
            select(
                SensorReading.tag_id.label("tag_id"),
                func.max(SensorReading.recorded_at).label("max_at"),
            )
            .where(*conditions)
            .group_by(SensorReading.tag_id)
            .subquery()
        )
        stmt = (
            select(SensorReading)
            .join(
                latest,
                and_(
                    SensorReading.tag_id == latest.c.tag_id,
                    SensorReading.recorded_at == latest.c.max_at,
                ),
            )
            .where(*conditions)
            .order_by(SensorReading.recorded_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def readings_window(
        self,
        *,
        organization_id: str,
        tag_ids: list[str],
        start: datetime,
        end: datetime,
        limit: int = 20000,
    ) -> list[SensorReading]:
        if not tag_ids:
            return []
        stmt = (
            select(SensorReading)
            .where(
                self._tenant(organization_id),
                SensorReading.tag_id.in_(tag_ids),
                SensorReading.recorded_at >= start,
                SensorReading.recorded_at <= end,
            )
            .order_by(SensorReading.tag_id, SensorReading.recorded_at)
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def latest_before(
        self,
        *,
        organization_id: str,
        tag_ids: list[str],
        before: datetime,
    ) -> list[SensorReading]:
        return await self.latest_readings(
            organization_id=organization_id, tag_ids=tag_ids, at_or_before=before
        )


class ProductionTargetRepository(BaseRepository[ProductionTarget]):
    model = ProductionTarget

    async def list_active(
        self,
        *,
        organization_id: str,
        production_line_id: str | None = None,
        machine_id: str | None = None,
        metric_key: str | None = None,
        period: str | None = None,
        at: datetime | None = None,
    ) -> list[ProductionTarget]:
        conditions = [*self._scoped_where(organization_id), ProductionTarget.is_active.is_(True)]
        if production_line_id is not None:
            conditions.append(ProductionTarget.production_line_id == production_line_id)
        if machine_id is not None:
            conditions.append(ProductionTarget.machine_id == machine_id)
        if metric_key is not None:
            conditions.append(ProductionTarget.metric_key == metric_key)
        if period is not None:
            conditions.append(ProductionTarget.period == period)
        if at is not None:
            conditions.append(
                (ProductionTarget.effective_from.is_(None))
                | (ProductionTarget.effective_from <= at)
            )
            conditions.append(
                (ProductionTarget.effective_to.is_(None)) | (ProductionTarget.effective_to >= at)
            )
        stmt = select(ProductionTarget).where(*conditions).order_by(ProductionTarget.created_at)
        return list((await self._session.execute(stmt)).scalars().all())


class DowntimeEventRepository(BaseRepository[DowntimeEvent]):
    model = DowntimeEvent

    async def list_overlapping(
        self,
        *,
        organization_id: str,
        start: datetime,
        end: datetime,
        production_line_id: str | None = None,
        machine_id: str | None = None,
        reliable_only: bool = True,
    ) -> list[DowntimeEvent]:
        conditions = [
            *self._scoped_where(organization_id),
            DowntimeEvent.started_at <= end,
            (DowntimeEvent.ended_at.is_(None)) | (DowntimeEvent.ended_at >= start),
        ]
        if production_line_id is not None:
            conditions.append(DowntimeEvent.production_line_id == production_line_id)
        if machine_id is not None:
            conditions.append(DowntimeEvent.machine_id == machine_id)
        if reliable_only:
            conditions.append(DowntimeEvent.is_reliable.is_(True))
        stmt = select(DowntimeEvent).where(*conditions).order_by(DowntimeEvent.started_at)
        return list((await self._session.execute(stmt)).scalars().all())


class IndustrialAlertRuleRepository(BaseRepository[IndustrialAlertRule]):
    model = IndustrialAlertRule

    async def get_by_key(self, *, organization_id: str, key: str) -> IndustrialAlertRule | None:
        stmt = select(IndustrialAlertRule).where(
            *self._scoped_where(organization_id), IndustrialAlertRule.key == key
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_enabled(self, *, organization_id: str) -> list[IndustrialAlertRule]:
        stmt = (
            select(IndustrialAlertRule)
            .where(
                *self._scoped_where(organization_id),
                IndustrialAlertRule.enabled.is_(True),
            )
            .order_by(IndustrialAlertRule.created_at)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class IndustrialAlertRepository(BaseRepository[IndustrialAlert]):
    model = IndustrialAlert

    async def list_filtered(
        self,
        *,
        organization_id: str,
        status: str | None = None,
        severity: str | None = None,
        alert_type: str | None = None,
        machine_id: str | None = None,
        production_line_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[IndustrialAlert]:
        conditions = [*self._scoped_where(organization_id)]
        if status:
            conditions.append(IndustrialAlert.status == status)
        if severity:
            conditions.append(IndustrialAlert.severity == severity)
        if alert_type:
            conditions.append(IndustrialAlert.alert_type == alert_type)
        if machine_id:
            conditions.append(IndustrialAlert.machine_id == machine_id)
        if production_line_id:
            conditions.append(IndustrialAlert.production_line_id == production_line_id)
        if start:
            conditions.append(IndustrialAlert.detected_at >= start)
        if end:
            conditions.append(IndustrialAlert.detected_at <= end)
        stmt = (
            select(IndustrialAlert)
            .where(*conditions)
            .order_by(IndustrialAlert.detected_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def find_open_by_dedupe(
        self, *, organization_id: str, dedupe_key: str
    ) -> IndustrialAlert | None:
        stmt = (
            select(IndustrialAlert)
            .where(
                *self._scoped_where(organization_id),
                IndustrialAlert.dedupe_key == dedupe_key,
                IndustrialAlert.status.in_(("open", "acknowledged")),
            )
            .order_by(IndustrialAlert.detected_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def counts_by_status(self, *, organization_id: str) -> dict[str, int]:
        stmt = (
            select(IndustrialAlert.status, func.count())
            .where(*self._scoped_where(organization_id))
            .group_by(IndustrialAlert.status)
        )
        return {status: int(count) for status, count in (await self._session.execute(stmt)).all()}


class ProductionReportRepository(BaseRepository[ProductionReport]):
    model = ProductionReport

    async def list_filtered(
        self,
        *,
        organization_id: str,
        report_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ProductionReport]:
        conditions = [*self._scoped_where(organization_id)]
        if report_type:
            conditions.append(ProductionReport.report_type == report_type)
        stmt = (
            select(ProductionReport)
            .where(*conditions)
            .order_by(ProductionReport.generated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())
