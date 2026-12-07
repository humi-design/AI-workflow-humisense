"""Read-only industrial data adapter for Layer 06.

Only this module translates Humisense ORM rows into the canonical ML input
contracts. It never updates source readings.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BadRequestError
from app.ml.contracts import (
    MachineScope,
    ProductionPoint,
    ProductionSeries,
    SensorPoint,
    SensorSeries,
)
from app.models.industrial import IndustrialTag, Machine, ProductionLine, SensorReading
from app.repositories.base import utcnow

_PRODUCTION_HINTS = ("productioncount", "unitsproduced", "production_count", "output")
_REJECTION_HINTS = ("reject", "scrap", "defect")


def _is_production_tag(tag: IndustrialTag) -> bool:
    metadata = tag.metadata_json or {}
    role = str(metadata.get("ml_role") or metadata.get("role") or "").lower()
    if role in {"production", "units_produced", "production_count"}:
        return True
    text = f"{tag.tag_key} {tag.name}".lower()
    return any(hint in text for hint in _PRODUCTION_HINTS)


def _is_rejection_tag(tag: IndustrialTag) -> bool:
    metadata = tag.metadata_json or {}
    role = str(metadata.get("ml_role") or metadata.get("role") or "").lower()
    if role in {"rejection", "units_rejected", "rejects"}:
        return True
    text = f"{tag.tag_key} {tag.name}".lower()
    return any(hint in text for hint in _REJECTION_HINTS)


def _synthetic(rows: list[SensorReading]) -> bool:
    return any((row.data_origin or "REAL").upper() == "SIMULATED" for row in rows)


class IndustrialDataAdapter:
    """Tenant-scoped, bounded, read-only access to industrial data."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    def _window(self, start: datetime | None, end: datetime | None) -> tuple[datetime, datetime]:
        end_at = end or utcnow()
        start_at = start or (end_at - timedelta(days=min(7, self.settings.ml_max_window_days)))
        if start_at >= end_at:
            raise BadRequestError("The start time must be before the end time.")
        if (end_at - start_at).days > self.settings.ml_max_window_days:
            raise BadRequestError(
                f"ML analysis windows are limited to {self.settings.ml_max_window_days} days."
            )
        return start_at, end_at

    async def list_scopes(
        self,
        *,
        organization_id: str,
        site: str | None = None,
        production_line_id: str | None = None,
        machine_id: str | None = None,
        limit: int = 200,
    ) -> list[MachineScope]:
        conditions = [Machine.organization_id == organization_id, Machine.is_active.is_(True)]
        if production_line_id:
            conditions.append(Machine.production_line_id == production_line_id)
        if machine_id:
            conditions.append(Machine.id == machine_id)
        if site:
            conditions.append(ProductionLine.site == site)
        stmt = (
            select(Machine, ProductionLine)
            .outerjoin(ProductionLine, ProductionLine.id == Machine.production_line_id)
            .where(*conditions)
            .order_by(Machine.code)
            .limit(min(max(limit, 1), 500))
        )
        rows = list((await self.session.execute(stmt)).all())
        tag_counts: dict[str, int] = {}
        if rows:
            machine_ids = [machine.id for machine, _ in rows]
            tag_rows = (
                await self.session.execute(
                    select(IndustrialTag.machine_id).where(
                        IndustrialTag.organization_id == organization_id,
                        IndustrialTag.machine_id.in_(machine_ids),
                        IndustrialTag.is_active.is_(True),
                    )
                )
            ).scalars()
            for value in tag_rows:
                if value:
                    tag_counts[value] = tag_counts.get(value, 0) + 1
        return [
            MachineScope(
                machine_id=machine.id,
                code=machine.code,
                name=machine.name,
                machine_type=machine.machine_type,
                production_line_id=machine.production_line_id,
                production_line_code=line.code if line else None,
                site=line.site if line else None,
                tag_count=tag_counts.get(machine.id, 0),
            )
            for machine, line in rows
        ]

    async def load_series(
        self,
        *,
        organization_id: str,
        machine_id: str | None = None,
        tag_id: str | None = None,
        production_line_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        max_tags: int = 50,
        limit: int | None = None,
    ) -> list[SensorSeries]:
        start_at, end_at = self._window(start, end)
        tag_conditions = [
            IndustrialTag.organization_id == organization_id,
            IndustrialTag.is_active.is_(True),
        ]
        if machine_id:
            tag_conditions.append(IndustrialTag.machine_id == machine_id)
        if tag_id:
            tag_conditions.append(IndustrialTag.id == tag_id)
        if production_line_id:
            tag_conditions.append(IndustrialTag.production_line_id == production_line_id)
        tag_stmt = (
            select(IndustrialTag, Machine, ProductionLine)
            .outerjoin(Machine, Machine.id == IndustrialTag.machine_id)
            .outerjoin(ProductionLine, ProductionLine.id == IndustrialTag.production_line_id)
            .where(*tag_conditions)
            .order_by(IndustrialTag.tag_key)
            .limit(min(max(max_tags, 1), 200))
        )
        tag_rows = list((await self.session.execute(tag_stmt)).all())
        if not tag_rows:
            return []
        row_limit = min(
            limit or self.settings.ml_max_points_per_series,
            self.settings.ml_max_points_per_series,
        )
        result: list[SensorSeries] = []
        for tag, machine, line in tag_rows:
            reading_stmt = (
                select(SensorReading)
                .where(
                    SensorReading.organization_id == organization_id,
                    SensorReading.tag_id == tag.id,
                    SensorReading.recorded_at >= start_at,
                    SensorReading.recorded_at <= end_at,
                    SensorReading.value_float.is_not(None),
                )
                .order_by(SensorReading.recorded_at)
                .limit(row_limit)
            )
            rows = list((await self.session.execute(reading_stmt)).scalars().all())
            if not rows:
                continue
            result.append(
                SensorSeries(
                    tag_id=tag.id,
                    tag_key=tag.tag_key,
                    sensor_name=tag.name,
                    machine_id=tag.machine_id,
                    machine_code=machine.code if machine else None,
                    machine_type=machine.machine_type if machine else None,
                    production_line_id=tag.production_line_id,
                    production_line_code=line.code if line else None,
                    site=line.site if line else None,
                    unit=tag.unit,
                    points=[
                        SensorPoint(
                            timestamp=row.recorded_at,
                            value=float(row.value_float),
                            quality=row.quality.value
                            if hasattr(row.quality, "value")
                            else str(row.quality),
                            source_reading_id=row.id,
                            data_origin=row.data_origin or "REAL",
                        )
                        for row in rows
                    ],
                )
            )
        return result

    async def load_production(
        self,
        *,
        organization_id: str,
        machine_id: str | None = None,
        production_line_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int | None = None,
    ) -> ProductionSeries:
        start_at, end_at = self._window(start, end)
        conditions = [
            IndustrialTag.organization_id == organization_id,
            IndustrialTag.is_active.is_(True),
        ]
        if machine_id:
            conditions.append(IndustrialTag.machine_id == machine_id)
        if production_line_id:
            conditions.append(IndustrialTag.production_line_id == production_line_id)
        tags = list(
            (await self.session.execute(select(IndustrialTag).where(*conditions))).scalars().all()
        )
        produced_tags = [tag for tag in tags if _is_production_tag(tag)]
        rejected_tags = [tag for tag in tags if _is_rejection_tag(tag)]
        if not produced_tags:
            return ProductionSeries(machine_id=machine_id, machine_code=None, points=[])
        row_limit = min(
            limit or self.settings.ml_max_points_per_series,
            self.settings.ml_max_points_per_series,
        )
        rows: list[SensorReading] = []
        for tag in produced_tags + rejected_tags:
            tag_rows = (
                await self.session.execute(
                    select(SensorReading)
                    .where(
                        SensorReading.organization_id == organization_id,
                        SensorReading.tag_id == tag.id,
                        SensorReading.recorded_at >= start_at,
                        SensorReading.recorded_at <= end_at,
                        SensorReading.value_float.is_not(None),
                    )
                    .order_by(SensorReading.recorded_at)
                    .limit(row_limit)
                )
            ).scalars()
            rows.extend(tag_rows)
        produced_ids = {tag.id for tag in produced_tags}
        rejected_ids = {tag.id for tag in rejected_tags}
        buckets: dict[datetime, dict[str, Any]] = {}
        for row in rows:
            key = row.recorded_at.replace(second=0, microsecond=0)
            bucket = buckets.setdefault(
                key, {"produced": None, "rejected": None, "origin": row.data_origin or "REAL"}
            )
            if row.tag_id in produced_ids:
                bucket["produced"] = float(row.value_float)
            elif row.tag_id in rejected_ids:
                bucket["rejected"] = float(row.value_float)
        points = [
            ProductionPoint(
                timestamp=key,
                units_produced=float(bucket["produced"]),
                units_rejected=bucket["rejected"],
                data_origin=bucket["origin"],
            )
            for key, bucket in sorted(buckets.items())
            if bucket["produced"] is not None
        ]
        machine_code = None
        if machine_id:
            machine = (
                await self.session.execute(
                    select(Machine).where(
                        Machine.id == machine_id, Machine.organization_id == organization_id
                    )
                )
            ).scalar_one_or_none()
            machine_code = machine.code if machine else None
        return ProductionSeries(machine_id=machine_id, machine_code=machine_code, points=points)
