"""Layer 13 production intelligence service.

The service reads existing industrial telemetry, ML findings and downtime
events. It never invents readings, OEE or downtime.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.copilot.investigation import CopilotInvestigationService
from app.core.config import Settings
from app.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.ml.findings import FindingsService
from app.models.enums import ReadingQuality, WorkItemPriority
from app.models.industrial import Anomaly, IndustrialTag, Machine, ProductionLine, SensorReading
from app.models.ml import MLFinding
from app.models.production import (
    DowntimeEvent,
    IndustrialAlert,
    IndustrialAlertRule,
    ProductionReport,
    ProductionTarget,
)
from app.models.work import Task
from app.production.contracts import (
    METRIC_LABELS,
    Aggregation,
    AlertCondition,
    AlertSeverity,
    AlertStatus,
    AlertType,
    DataStatus,
    ProductionMetric,
    ReportType,
    TrendGranularity,
    aggregation_for_tag,
    metric_for_tag,
    normalize_ml_severity,
)
from app.repositories.base import utcnow
from app.repositories.copilot import CopilotInvestigationRepository
from app.repositories.industrial import (
    IndustrialTagRepository,
    MachineRepository,
    ProductionLineRepository,
)
from app.repositories.production import (
    DowntimeEventRepository,
    IndustrialAlertRepository,
    IndustrialAlertRuleRepository,
    ProductionReportRepository,
    ProductionTargetRepository,
    ProductionTelemetryRepository,
)
from app.repositories.work import TaskRepository
from app.schemas.production import (
    AlertMaintenanceTaskCreate,
    AlertRuleCreate,
    AlertRuleUpdate,
    DowntimeEventCreate,
    ProductionReportCreate,
    ProductionTargetCreate,
)
from app.schemas.work import TaskCreate
from app.services.operations import AuditService, NotificationService
from app.services.permissions import (
    COPILOT_USE,
)
from app.services.validation import (
    require_employee,
    require_machine,
    require_production_line,
    require_tag,
)
from app.services.work import TaskService

_COUNT_METRICS = {
    ProductionMetric.PRODUCTION_COUNT,
    ProductionMetric.GOOD_COUNT,
    ProductionMetric.SCRAP_COUNT,
}


class ProductionIntelligenceService:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.lines = ProductionLineRepository(session)
        self.machines = MachineRepository(session)
        self.tags = IndustrialTagRepository(session)
        self.telemetry = ProductionTelemetryRepository(session)
        self.targets = ProductionTargetRepository(session)
        self.downtime = DowntimeEventRepository(session)
        self.rules = IndustrialAlertRuleRepository(session)
        self.alerts = IndustrialAlertRepository(session)
        self.reports = ProductionReportRepository(session)
        self.audit = AuditService(session)
        self.notifications = NotificationService(session)

    # ------------------------------------------------------------------
    # Time and metric helpers
    # ------------------------------------------------------------------
    @staticmethod
    def resolve_range(start: datetime | None, end: datetime | None) -> tuple[datetime, datetime]:
        now = utcnow()
        resolved_end = end or now
        resolved_start = start or (resolved_end - timedelta(hours=24))
        if resolved_start >= resolved_end:
            raise BadRequestError("start must be before end.")
        if resolved_end - resolved_start > timedelta(days=366):
            raise BadRequestError("The requested range cannot exceed 366 days.")
        return resolved_start, resolved_end

    @staticmethod
    def _as_naive(value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value

    def _stale_seconds(self, tag: IndustrialTag) -> int:
        metadata = dict(tag.metadata_json or {})
        try:
            value = int(metadata.get("stale_after_seconds") or 0)
        except (TypeError, ValueError):
            value = 0
        return value or self.settings.production_stale_after_seconds

    def _is_stale(self, tag: IndustrialTag, reading: SensorReading | None, now: datetime) -> bool:
        if reading is None:
            return True
        return reading.recorded_at < now - timedelta(seconds=self._stale_seconds(tag))

    @staticmethod
    def _quality_status(quality: ReadingQuality | str) -> DataStatus:
        value = quality.value if isinstance(quality, ReadingQuality) else str(quality)
        if value == ReadingQuality.BAD.value:
            return DataStatus.BAD_QUALITY
        if value == ReadingQuality.UNCERTAIN.value:
            return DataStatus.PARTIAL
        return DataStatus.OK

    def _metric_read(
        self, tag: IndustrialTag, reading: SensorReading | None, *, now: datetime
    ) -> dict[str, Any]:
        metric = metric_for_tag(tag)
        aggregation = aggregation_for_tag(tag, metric)
        stale = self._is_stale(tag, reading, now)
        status = DataStatus.NO_DATA
        detail = "No reading has been received for this tag."
        if reading is not None:
            status = self._quality_status(reading.quality)
            detail = None
            if stale:
                status = DataStatus.STALE
                detail = "The latest source reading is older than the configured freshness window."
        return {
            "metric": metric.value,
            "label": METRIC_LABELS.get(metric, "Other"),
            "tag_id": tag.id,
            "tag_key": tag.tag_key,
            "tag_name": tag.name,
            "unit": tag.unit,
            "value": reading.value_float if reading else None,
            "value_text": reading.value_text if reading else None,
            "quality": reading.quality.value
            if reading and isinstance(reading.quality, ReadingQuality)
            else (str(reading.quality) if reading else "unknown"),
            "recorded_at": reading.recorded_at if reading else None,
            "source": reading.source if reading else None,
            "data_origin": reading.data_origin if reading else None,
            "aggregation": aggregation.value,
            "is_stale": stale,
            "status": status,
            "detail": detail,
        }

    @staticmethod
    def _numeric(readings: list[SensorReading]) -> list[float]:
        return [
            float(item.value_float)
            for item in readings
            if item.value_float is not None and item.quality != ReadingQuality.BAD
        ]

    def _aggregate_values(
        self,
        values: list[float],
        aggregation: Aggregation,
        *,
        baseline: float | None = None,
    ) -> float | None:
        if not values:
            return None
        if aggregation == Aggregation.SUM:
            return float(sum(values))
        if aggregation == Aggregation.MIN:
            return float(min(values))
        if aggregation == Aggregation.MAX:
            return float(max(values))
        if aggregation == Aggregation.LAST:
            return float(values[-1])
        if aggregation == Aggregation.DELTA:
            start = baseline if baseline is not None else values[0]
            total = values[-1] - start
            if total >= 0:
                return float(total)
            # A counter reset is visible as a negative delta. Sum the positive
            # increments instead of reporting a negative production count.
            increments = [
                max(0.0, values[index] - values[index - 1]) for index in range(1, len(values))
            ]
            return float(sum(increments))
        return float(statistics.fmean(values))

    async def _load_context(
        self, *, organization_id: str, now: datetime
    ) -> tuple[list[ProductionLine], list[Machine], list[IndustrialTag], dict[str, SensorReading]]:
        lines = await self.lines.list(organization_id=organization_id, limit=500)
        machines = await self.machines.list(organization_id=organization_id, limit=1000)
        tags = await self.tags.list(organization_id=organization_id, limit=5000)
        active_tags = [tag for tag in tags if tag.is_active]
        latest = await self.telemetry.latest_readings(
            organization_id=organization_id,
            tag_ids=[tag.id for tag in active_tags],
            at_or_before=now,
        )
        return lines, machines, active_tags, {item.tag_id: item for item in latest}

    def _machine_read(
        self,
        machine: Machine,
        tags: list[IndustrialTag],
        latest: dict[str, SensorReading],
        *,
        line_name: str | None,
        now: datetime,
    ) -> dict[str, Any]:
        machine_tags = [tag for tag in tags if tag.machine_id == machine.id]
        readings = [self._metric_read(tag, latest.get(tag.id), now=now) for tag in machine_tags]
        metrics: dict[str, dict[str, Any]] = {}
        for item in readings:
            metric = item["metric"]
            if metric == ProductionMetric.OTHER.value:
                continue
            existing = metrics.get(metric)
            if existing is None or existing["status"] == DataStatus.NO_DATA:
                metrics[metric] = item
        quality_summary = {"good": 0, "uncertain": 0, "bad": 0, "missing": 0, "stale": 0}
        for item in readings:
            if item["status"] == DataStatus.NO_DATA:
                quality_summary["missing"] += 1
            elif item["status"] == DataStatus.STALE:
                quality_summary["stale"] += 1
            elif item["quality"] == ReadingQuality.BAD.value:
                quality_summary["bad"] += 1
            elif item["quality"] == ReadingQuality.UNCERTAIN.value:
                quality_summary["uncertain"] += 1
            else:
                quality_summary["good"] += 1
        timestamps = [item["recorded_at"] for item in readings if item["recorded_at"] is not None]
        last_updated = max(timestamps) if timestamps else None
        if not machine_tags:
            data_status = DataStatus.NO_DATA
            detail = "No active tags are mapped to this machine."
        elif not timestamps:
            data_status = DataStatus.NO_DATA
            detail = "No source readings have been received for the mapped tags."
        elif quality_summary["bad"] or quality_summary["stale"]:
            data_status = DataStatus.PARTIAL
            detail = "Some mapped tags have bad quality or stale source readings."
        else:
            data_status = DataStatus.OK
            detail = None
        return {
            "id": machine.id,
            "code": machine.code,
            "name": machine.name,
            "machine_type": machine.machine_type,
            "status": machine.status.value
            if hasattr(machine.status, "value")
            else str(machine.status),
            "production_line_id": machine.production_line_id,
            "production_line_name": line_name,
            "metrics": metrics,
            "readings": readings,
            "quality_summary": quality_summary,
            "last_updated": last_updated,
            "data_status": data_status,
            "data_detail": detail,
        }

    # ------------------------------------------------------------------
    # Production output and line monitoring
    # ------------------------------------------------------------------
    @staticmethod
    def _scope_tags(
        tags: list[IndustrialTag],
        *,
        production_line_id: str | None = None,
        machine_id: str | None = None,
    ) -> list[IndustrialTag]:
        scoped = tags
        if production_line_id is not None:
            scoped = [tag for tag in scoped if tag.production_line_id == production_line_id]
        if machine_id is not None:
            scoped = [tag for tag in scoped if tag.machine_id == machine_id]
        return scoped

    async def _output_for_tags(
        self,
        *,
        organization_id: str,
        tags: list[IndustrialTag],
        start: datetime,
        end: datetime,
    ) -> dict[str, Any]:
        production_tags = [
            tag for tag in tags if metric_for_tag(tag) in _COUNT_METRICS and tag.is_active
        ]
        if not production_tags:
            return {
                "value": None,
                "unit": None,
                "status": DataStatus.NO_DATA,
                "detail": "No production-count tags are mapped to this scope.",
                "sample_count": 0,
                "source_timestamp": None,
            }
        readings = await self.telemetry.readings_window(
            organization_id=organization_id,
            tag_ids=[tag.id for tag in production_tags],
            start=start,
            end=end,
            limit=self.settings.production_max_trend_points,
        )
        baselines = await self.telemetry.latest_before(
            organization_id=organization_id,
            tag_ids=[tag.id for tag in production_tags],
            before=start,
        )
        by_tag: dict[str, list[SensorReading]] = defaultdict(list)
        for reading in readings:
            by_tag[reading.tag_id].append(reading)
        baseline_by_tag = {item.tag_id: item for item in baselines}
        total = 0.0
        known = 0
        sample_count = 0
        latest_timestamp: datetime | None = None
        unit: str | None = None
        partial = False
        for tag in production_tags:
            values = self._numeric(by_tag.get(tag.id, []))
            if not values:
                partial = True
                continue
            aggregation = aggregation_for_tag(tag, metric_for_tag(tag))
            baseline_reading = baseline_by_tag.get(tag.id)
            baseline = (
                float(baseline_reading.value_float)
                if baseline_reading is not None and baseline_reading.value_float is not None
                else None
            )
            value = self._aggregate_values(values, aggregation, baseline=baseline)
            if value is None:
                partial = True
                continue
            total += value
            known += 1
            sample_count += len(values)
            unit = unit or tag.unit
            timestamps = [item.recorded_at for item in by_tag[tag.id]]
            if timestamps:
                latest_timestamp = (
                    max(latest_timestamp, max(timestamps)) if latest_timestamp else max(timestamps)
                )
        if known == 0:
            return {
                "value": None,
                "unit": unit,
                "status": DataStatus.NO_DATA,
                "detail": "No valid production readings were found in this range.",
                "sample_count": sample_count,
                "source_timestamp": latest_timestamp,
            }
        status = DataStatus.PARTIAL if partial else DataStatus.OK
        return {
            "value": round(total, 4),
            "unit": unit,
            "status": status,
            "detail": "Some mapped production tags had no valid readings." if partial else None,
            "sample_count": sample_count,
            "source_timestamp": latest_timestamp,
        }

    async def _find_target(
        self,
        *,
        organization_id: str,
        production_line_id: str | None,
        machine_id: str | None,
        metric_key: str = "production_count",
        period: str = "daily",
        at: datetime,
    ) -> ProductionTarget | None:
        targets = await self.targets.list_active(
            organization_id=organization_id,
            metric_key=metric_key,
            period=period,
            at=at,
        )
        scoped = [
            item
            for item in targets
            if (machine_id and item.machine_id == machine_id)
            or (
                not machine_id
                and production_line_id
                and item.production_line_id == production_line_id
            )
            or (
                not machine_id
                and not production_line_id
                and item.production_line_id is None
                and item.machine_id is None
            )
        ]
        scoped.sort(key=lambda item: 1 if item.machine_id else 0, reverse=True)
        return scoped[0] if scoped else None

    def _overlap_seconds(
        self, events: list[DowntimeEvent], start: datetime, end: datetime
    ) -> float:
        total = 0.0
        for event in events:
            event_start = max(event.started_at, start)
            event_end = min(event.ended_at or end, end)
            if event_end > event_start:
                total += (event_end - event_start).total_seconds()
        return total

    async def _line_read(
        self,
        *,
        organization_id: str,
        line: ProductionLine,
        machines: list[Machine],
        tags: list[IndustrialTag],
        start: datetime,
        end: datetime,
        now: datetime,
        alert_counts: dict[str, int],
    ) -> dict[str, Any]:
        line_machines = [machine for machine in machines if machine.production_line_id == line.id]
        line_tags = [
            tag
            for tag in tags
            if tag.production_line_id == line.id or tag.machine_id in {m.id for m in line_machines}
        ]
        output = await self._output_for_tags(
            organization_id=organization_id, tags=line_tags, start=start, end=end
        )
        target = await self._find_target(
            organization_id=organization_id,
            production_line_id=line.id,
            machine_id=None,
            metric_key="production_count",
            period="daily",
            at=end,
        )
        if target is not None:
            output["target_value"] = target.target_value
            output["achievement_percent"] = (
                round((output["value"] / target.target_value) * 100, 2)
                if output["value"] is not None and target.target_value
                else None
            )
        events = await self.downtime.list_overlapping(
            organization_id=organization_id,
            start=start,
            end=end,
            production_line_id=line.id,
            reliable_only=True,
        )
        duration = max((end - start).total_seconds(), 1.0)
        if events:
            downtime_seconds = self._overlap_seconds(events, start, end)
            downtime = {
                "key": "downtime",
                "label": "Downtime",
                "value": round(downtime_seconds / 60, 2),
                "unit": "minutes",
                "status": DataStatus.OK,
                "detail": "Calculated only from reliable downtime events.",
                "target_value": None,
                "achievement_percent": None,
                "sample_count": len(events),
                "source_timestamp": max((event.ended_at or event.started_at) for event in events),
            }
            utilization = {
                "key": "utilization",
                "label": "Utilization",
                "value": round(max(0.0, (duration - downtime_seconds) / duration) * 100, 2),
                "unit": "%",
                "status": DataStatus.OK,
                "detail": "Available only because reliable downtime events cover this range.",
                "target_value": None,
                "achievement_percent": None,
                "sample_count": len(events),
                "source_timestamp": downtime["source_timestamp"],
            }
        else:
            downtime = {
                "key": "downtime",
                "label": "Downtime",
                "value": None,
                "unit": "minutes",
                "status": DataStatus.UNAVAILABLE,
                "detail": "No reliable downtime-state events exist for this range.",
                "target_value": None,
                "achievement_percent": None,
                "sample_count": 0,
                "source_timestamp": None,
            }
            utilization = {
                "key": "utilization",
                "label": "Utilization",
                "value": None,
                "unit": "%",
                "status": DataStatus.UNAVAILABLE,
                "detail": "Utilization is withheld without reliable downtime-state data.",
                "target_value": None,
                "achievement_percent": None,
                "sample_count": 0,
                "source_timestamp": None,
            }
        running = len(
            [
                machine
                for machine in line_machines
                if (
                    machine.status.value
                    if hasattr(machine.status, "value")
                    else str(machine.status)
                )
                == "running"
            ]
        )
        status = DataStatus.OK
        if output["status"] != DataStatus.OK:
            status = output["status"]
        elif downtime["status"] != DataStatus.OK:
            status = DataStatus.PARTIAL
        return {
            "id": line.id,
            "code": line.code,
            "name": line.name,
            "site": line.site,
            "status": line.status.value if hasattr(line.status, "value") else str(line.status),
            "machine_count": len(line_machines),
            "running_count": running,
            "output": {
                "key": "production_output",
                "label": "Production output",
                **output,
            },
            "utilization": utilization,
            "downtime": downtime,
            "active_alerts": alert_counts.get(line.id, 0),
            "data_status": status,
        }

    # ------------------------------------------------------------------
    # Trends
    # ------------------------------------------------------------------
    def _shift_hours(self) -> int:
        hours = int(self.settings.production_shift_hours)
        if hours < 1 or 24 % hours != 0:
            raise BadRequestError("production_shift_hours must divide 24.")
        return hours

    def _bucket_start(self, value: datetime, granularity: TrendGranularity) -> datetime:
        if granularity == TrendGranularity.HOUR:
            return value.replace(minute=0, second=0, microsecond=0)
        if granularity == TrendGranularity.SHIFT:
            hours = self._shift_hours()
            return value.replace(
                hour=(value.hour // hours) * hours, minute=0, second=0, microsecond=0
            )
        if granularity == TrendGranularity.DAY:
            return value.replace(hour=0, minute=0, second=0, microsecond=0)
        day = value.replace(hour=0, minute=0, second=0, microsecond=0)
        return day - timedelta(days=day.weekday())

    def _next_bucket(self, value: datetime, granularity: TrendGranularity) -> datetime:
        if granularity == TrendGranularity.HOUR:
            return value + timedelta(hours=1)
        if granularity == TrendGranularity.SHIFT:
            return value + timedelta(hours=self._shift_hours())
        if granularity == TrendGranularity.DAY:
            return value + timedelta(days=1)
        return value + timedelta(days=7)

    def _bucket_label(self, value: datetime, granularity: TrendGranularity) -> str:
        if granularity == TrendGranularity.HOUR:
            return value.strftime("%Y-%m-%d %H:00")
        if granularity == TrendGranularity.SHIFT:
            end = value + timedelta(hours=self._shift_hours())
            index = value.hour // self._shift_hours() + 1
            return f"Shift {index} · {value:%H:%M}–{end:%H:%M}"
        if granularity == TrendGranularity.DAY:
            return value.strftime("%Y-%m-%d")
        return f"Week of {value:%Y-%m-%d}"

    def _buckets(
        self, start: datetime, end: datetime, granularity: TrendGranularity
    ) -> list[tuple[datetime, datetime]]:
        cursor = self._bucket_start(start, granularity)
        result: list[tuple[datetime, datetime]] = []
        while cursor < end and len(result) < 2000:
            bucket_end = min(self._next_bucket(cursor, granularity), end)
            result.append((cursor, bucket_end))
            cursor = self._next_bucket(cursor, granularity)
        return result

    async def trend(
        self,
        *,
        organization_id: str,
        start: datetime | None = None,
        end: datetime | None = None,
        granularity: TrendGranularity = TrendGranularity.HOUR,
        production_line_id: str | None = None,
        machine_id: str | None = None,
        metric: str | None = None,
    ) -> dict[str, Any]:
        start, end = self.resolve_range(start, end)
        now = utcnow()
        lines, machines, tags, latest = await self._load_context(
            organization_id=organization_id, now=now
        )
        scoped_tags = self._scope_tags(
            tags, production_line_id=production_line_id, machine_id=machine_id
        )
        requested = metric or ProductionMetric.PRODUCTION_COUNT.value
        try:
            requested_metric = ProductionMetric(requested)
        except ValueError as exc:
            raise BadRequestError("Unknown production metric.") from exc
        metric_tags = [tag for tag in scoped_tags if metric_for_tag(tag) == requested_metric]
        if not metric_tags:
            label = (
                "Production output"
                if requested_metric in _COUNT_METRICS
                else METRIC_LABELS.get(requested_metric, requested)
            )
            return {
                "start": start,
                "end": end,
                "granularity": granularity,
                "series": [
                    {
                        "key": f"{requested_metric.value}_series",
                        "label": label,
                        "metric": requested_metric.value,
                        "unit": None,
                        "aggregation": Aggregation.DELTA.value
                        if requested_metric in _COUNT_METRICS
                        else Aggregation.AVG.value,
                        "granularity": granularity,
                        "points": [],
                        "status": DataStatus.NO_DATA,
                        "detail": "No active tags are mapped to this metric in the selected scope.",
                    }
                ],
            }
        readings = await self.telemetry.readings_window(
            organization_id=organization_id,
            tag_ids=[tag.id for tag in metric_tags],
            start=start,
            end=end,
            limit=self.settings.production_max_trend_points,
        )
        baselines = await self.telemetry.latest_before(
            organization_id=organization_id,
            tag_ids=[tag.id for tag in metric_tags],
            before=start,
        )
        by_tag: dict[str, list[SensorReading]] = defaultdict(list)
        for reading in readings:
            by_tag[reading.tag_id].append(reading)
        baseline_by_tag = {item.tag_id: item for item in baselines}
        buckets = self._buckets(start, end, granularity)
        per_tag_points: dict[str, list[dict[str, Any]]] = {}
        unit: str | None = None
        for tag in metric_tags:
            unit = unit or tag.unit
            aggregation = aggregation_for_tag(tag, requested_metric)
            baseline_value = (
                float(baseline_by_tag[tag.id].value_float)
                if tag.id in baseline_by_tag and baseline_by_tag[tag.id].value_float is not None
                else None
            )
            tag_readings = by_tag.get(tag.id, [])
            previous_value = baseline_value
            points: list[dict[str, Any]] = []
            for bucket_start, bucket_end in buckets:
                bucket_readings = [
                    item for item in tag_readings if bucket_start <= item.recorded_at < bucket_end
                ]
                values = self._numeric(bucket_readings)
                value: float | None = None
                if values:
                    if aggregation == Aggregation.DELTA:
                        value = self._aggregate_values(values, aggregation, baseline=previous_value)
                    else:
                        value = self._aggregate_values(values, aggregation)
                    previous_value = values[-1]
                points.append(
                    {
                        "value": value,
                        "sample_count": len(values),
                        "source_timestamp": max(
                            (item.recorded_at for item in bucket_readings), default=None
                        ),
                    }
                )
            per_tag_points[tag.id] = points
        combined: list[dict[str, Any]] = []
        for index, (bucket_start, bucket_end) in enumerate(buckets):
            values = [
                item[index]["value"]
                for item in per_tag_points.values()
                if item[index]["value"] is not None
            ]
            sample_count = sum(item[index]["sample_count"] for item in per_tag_points.values())
            if not values:
                combined.append(
                    {
                        "bucket_start": bucket_start,
                        "bucket_end": bucket_end,
                        "label": self._bucket_label(bucket_start, granularity),
                        "value": None,
                        "sample_count": 0,
                        "status": DataStatus.NO_DATA,
                    }
                )
                continue
            value = (
                float(sum(values))
                if requested_metric in _COUNT_METRICS
                else float(statistics.fmean(values))
            )
            combined.append(
                {
                    "bucket_start": bucket_start,
                    "bucket_end": bucket_end,
                    "label": self._bucket_label(bucket_start, granularity),
                    "value": round(value, 4),
                    "sample_count": sample_count,
                    "status": DataStatus.OK,
                }
            )
        missing_buckets = sum(1 for item in combined if item["status"] == DataStatus.NO_DATA)
        status = (
            DataStatus.NO_DATA
            if missing_buckets == len(combined)
            else DataStatus.PARTIAL
            if missing_buckets
            else DataStatus.OK
        )
        label = (
            "Production output"
            if requested_metric in _COUNT_METRICS
            else METRIC_LABELS.get(requested_metric, requested)
        )
        if machine_id:
            machine = next((item for item in machines if item.id == machine_id), None)
            if machine:
                label = f"{machine.name} · {label}"
        elif production_line_id:
            line = next((item for item in lines if item.id == production_line_id), None)
            if line:
                label = f"{line.name} · {label}"
        aggregation = Aggregation.DELTA if requested_metric in _COUNT_METRICS else Aggregation.AVG
        return {
            "start": start,
            "end": end,
            "granularity": granularity,
            "series": [
                {
                    "key": f"{requested_metric.value}_series",
                    "label": label,
                    "metric": requested_metric.value,
                    "unit": unit,
                    "aggregation": aggregation.value,
                    "granularity": granularity,
                    "points": combined,
                    "status": status,
                    "detail": f"{missing_buckets} bucket(s) had no valid source readings."
                    if missing_buckets
                    else None,
                }
            ],
        }

    # ------------------------------------------------------------------
    # Dashboard and machine monitoring
    # ------------------------------------------------------------------
    async def machine_monitor(
        self,
        *,
        organization_id: str,
        machine_id: str | None = None,
        production_line_id: str | None = None,
        at: datetime | None = None,
    ) -> list[dict[str, Any]]:
        now = at or utcnow()
        lines, machines, tags, latest = await self._load_context(
            organization_id=organization_id, now=now
        )
        line_names = {line.id: line.name for line in lines}
        scoped = machines
        if machine_id:
            scoped = [item for item in scoped if item.id == machine_id]
        if production_line_id:
            scoped = [item for item in scoped if item.production_line_id == production_line_id]
        return [
            self._machine_read(
                machine,
                tags,
                latest,
                line_name=line_names.get(machine.production_line_id or ""),
                now=now,
            )
            for machine in scoped
        ]

    async def _active_alerts_by_line(self, *, organization_id: str) -> dict[str, int]:
        alerts = await self.alerts.list_filtered(
            organization_id=organization_id, status=AlertStatus.OPEN.value, limit=500
        )
        counts: dict[str, int] = defaultdict(int)
        for alert in alerts:
            if alert.production_line_id:
                counts[alert.production_line_id] += 1
        return dict(counts)

    async def _recent_anomalies(
        self, *, organization_id: str, start: datetime, end: datetime, machine_id: str | None = None
    ) -> list[dict[str, Any]]:
        findings = await FindingsService(self.session, self.settings).list_findings(
            organization_id=organization_id,
            machine_id=machine_id,
            start=start,
            end=end,
            limit=50,
        )
        machine_names = {
            machine.id: machine.name
            for machine in await self.machines.list(organization_id=organization_id, limit=1000)
        }
        result = [
            {
                "id": finding.id,
                "source": "ml_finding",
                "machine_id": finding.machine_id,
                "machine_name": machine_names.get(finding.machine_id or ""),
                "sensor_name": finding.sensor_name,
                "finding_type": finding.finding_type,
                "severity": finding.severity,
                "score": finding.score,
                "detected_at": finding.detected_at,
                "status": finding.status,
                "synthetic": finding.synthetic,
                "detail": finding.confidence_note or finding.limitations or None,
            }
            for finding in findings
        ]
        stmt = (
            select(Anomaly)
            .where(
                Anomaly.organization_id == organization_id,
                Anomaly.detected_at >= start,
                Anomaly.detected_at <= end,
            )
            .order_by(Anomaly.detected_at.desc())
            .limit(50)
        )
        if machine_id:
            stmt = stmt.where(Anomaly.machine_id == machine_id)
        anomalies = list((await self.session.execute(stmt)).scalars().all())
        result.extend(
            {
                "id": anomaly.id,
                "source": "industrial_anomaly",
                "machine_id": anomaly.machine_id,
                "machine_name": machine_names.get(anomaly.machine_id or ""),
                "sensor_name": None,
                "finding_type": anomaly.anomaly_type,
                "severity": anomaly.severity.value
                if hasattr(anomaly.severity, "value")
                else str(anomaly.severity),
                "score": anomaly.score,
                "detected_at": anomaly.detected_at,
                "status": anomaly.status.value
                if hasattr(anomaly.status, "value")
                else str(anomaly.status),
                "synthetic": False,
                "detail": anomaly.description,
            }
            for anomaly in anomalies
        )
        result.sort(key=lambda item: item["detected_at"], reverse=True)
        return result[:50]

    async def dashboard(
        self,
        *,
        organization_id: str,
        start: datetime | None = None,
        end: datetime | None = None,
        production_line_id: str | None = None,
    ) -> dict[str, Any]:
        start, end = self.resolve_range(start, end)
        now = utcnow()
        lines, machines, tags, latest = await self._load_context(
            organization_id=organization_id, now=now
        )
        alert_counts = await self._active_alerts_by_line(organization_id=organization_id)
        line_reads = [
            await self._line_read(
                organization_id=organization_id,
                line=line,
                machines=machines,
                tags=tags,
                start=start,
                end=end,
                now=now,
                alert_counts=alert_counts,
            )
            for line in lines
            if production_line_id is None or line.id == production_line_id
        ]
        line_names = {line.id: line.name for line in lines}
        machine_reads = [
            self._machine_read(
                machine,
                tags,
                latest,
                line_name=line_names.get(machine.production_line_id or ""),
                now=now,
            )
            for machine in machines
            if production_line_id is None or machine.production_line_id == production_line_id
        ]
        active_alerts = await self.alerts.list_filtered(
            organization_id=organization_id,
            status=AlertStatus.OPEN.value,
            limit=20,
        )
        alert_reads = await self.alert_reads(organization_id=organization_id, alerts=active_alerts)
        anomalies = await self._recent_anomalies(
            organization_id=organization_id, start=start, end=end
        )
        trend = await self.trend(
            organization_id=organization_id,
            start=start,
            end=end,
            granularity=TrendGranularity.DAY
            if end - start > timedelta(hours=48)
            else TrendGranularity.HOUR,
            production_line_id=production_line_id,
            metric=ProductionMetric.PRODUCTION_COUNT.value,
        )
        total_output = sum(
            item["output"]["value"] for item in line_reads if item["output"]["value"] is not None
        )
        output_known = any(item["output"]["value"] is not None for item in line_reads)
        target_total = sum(
            item["output"]["target_value"]
            for item in line_reads
            if item["output"].get("target_value") is not None
        )
        running = len([item for item in machine_reads if item["status"] == "running"])
        stale_tags = sum(
            1
            for item in latest.values()
            if item.recorded_at
            < now - timedelta(seconds=self.settings.production_stale_after_seconds)
        )
        missing_tags = len(tags) - len(latest)
        open_anomalies = len(
            [item for item in anomalies if item["status"] in {"open", "acknowledged"}]
        )
        kpis = [
            {
                "key": "production_output",
                "label": "Production output",
                "value": round(total_output, 2) if output_known else None,
                "display_value": f"{round(total_output, 0):,.0f}" if output_known else "No data",
                "unit": next(
                    (item["output"]["unit"] for item in line_reads if item["output"]["unit"]), None
                ),
                "target_value": round(target_total, 2) if target_total else None,
                "status": DataStatus.OK if output_known else DataStatus.NO_DATA,
                "tone": "ok" if output_known else "neutral",
                "detail": "Sum of known line output in the selected range.",
            },
            {
                "key": "machines_running",
                "label": "Machines running",
                "value": float(running),
                "display_value": f"{running}/{len(machine_reads)}",
                "unit": None,
                "target_value": None,
                "status": DataStatus.OK if machine_reads else DataStatus.NO_DATA,
                "tone": "ok" if machine_reads and running == len(machine_reads) else "warning",
                "detail": "Machine state comes from the asset record.",
            },
            {
                "key": "open_alerts",
                "label": "Open industrial alerts",
                "value": float(len(active_alerts)),
                "display_value": str(len(active_alerts)),
                "unit": None,
                "target_value": None,
                "status": DataStatus.OK if active_alerts else DataStatus.OK,
                "tone": "critical" if active_alerts else "ok",
                "detail": "Alerts from thresholds, ML, quality, stale readings and rules.",
            },
            {
                "key": "open_anomalies",
                "label": "Recent anomalies",
                "value": float(open_anomalies),
                "display_value": str(open_anomalies),
                "unit": None,
                "target_value": None,
                "status": DataStatus.OK if anomalies else DataStatus.NO_DATA,
                "tone": "critical" if open_anomalies else "neutral",
                "detail": "ML findings and industrial anomalies in the selected range.",
            },
            {
                "key": "stale_tags",
                "label": "Stale or missing tags",
                "value": float(stale_tags + max(0, missing_tags)),
                "display_value": str(stale_tags + max(0, missing_tags)),
                "unit": None,
                "target_value": None,
                "status": DataStatus.OK if tags else DataStatus.NO_DATA,
                "tone": "warning" if stale_tags or missing_tags else "ok",
                "detail": (
                    "Tags with no reading or a source timestamp older than the freshness window."
                ),
            },
        ]
        return {
            "generated_at": now,
            "period_start": start,
            "period_end": end,
            "kpis": kpis,
            "machines": machine_reads,
            "lines": line_reads,
            "active_alerts": alert_reads,
            "recent_anomalies": anomalies[:12],
            "output_trend": trend["series"][0] if trend["series"] else None,
            "report_types": [item.value for item in ReportType],
        }

    async def health(self, *, organization_id: str) -> dict[str, Any]:
        now = utcnow()
        lines, machines, tags, latest = await self._load_context(
            organization_id=organization_id, now=now
        )
        hour_ago = now - timedelta(hours=1)
        readings = await self.telemetry.readings_window(
            organization_id=organization_id,
            tag_ids=[tag.id for tag in tags],
            start=hour_ago,
            end=now,
            limit=self.settings.production_max_trend_points,
        )
        stale = sum(
            1
            for tag in tags
            if latest.get(tag.id) is None
            or latest[tag.id].recorded_at < now - timedelta(seconds=self._stale_seconds(tag))
        )
        open_alerts = await self.alerts.list_filtered(
            organization_id=organization_id, status=AlertStatus.OPEN.value, limit=1000
        )
        status = DataStatus.OK
        detail = None
        if not tags:
            status = DataStatus.NO_DATA
            detail = "No industrial tags are configured."
        elif stale:
            status = DataStatus.PARTIAL
            detail = f"{stale} tag(s) are stale or missing."
        return {
            "generated_at": now,
            "line_count": len(lines),
            "machine_count": len(machines),
            "tag_count": len(tags),
            "readings_last_hour": len(readings),
            "stale_tag_count": stale,
            "open_alert_count": len(open_alerts),
            "data_status": status,
            "detail": detail,
        }

    # ------------------------------------------------------------------
    # Alerts
    # ------------------------------------------------------------------
    @staticmethod
    def _normalise_severity(value: str | None) -> str:
        if value == "warning":
            return AlertSeverity.MEDIUM.value
        if value in {item.value for item in AlertSeverity}:
            return value or AlertSeverity.MEDIUM.value
        return AlertSeverity.MEDIUM.value

    async def alert_reads(
        self, *, organization_id: str, alerts: list[IndustrialAlert]
    ) -> list[dict[str, Any]]:
        lines = {
            item.id: item.name
            for item in await self.lines.list(organization_id=organization_id, limit=500)
        }
        machines = {
            item.id: item.name
            for item in await self.machines.list(organization_id=organization_id, limit=1000)
        }
        tags = {
            item.id: item
            for item in await self.tags.list(organization_id=organization_id, limit=5000)
        }
        result: list[dict[str, Any]] = []
        for alert in alerts:
            tag = tags.get(alert.tag_id or "")
            result.append(
                {
                    "id": alert.id,
                    "organization_id": alert.organization_id,
                    "rule_id": alert.rule_id,
                    "alert_type": alert.alert_type,
                    "severity": alert.severity,
                    "status": alert.status,
                    "source": alert.source,
                    "machine_id": alert.machine_id,
                    "machine_name": machines.get(alert.machine_id or ""),
                    "production_line_id": alert.production_line_id,
                    "production_line_name": lines.get(alert.production_line_id or ""),
                    "tag_id": alert.tag_id,
                    "tag_key": tag.tag_key if tag else None,
                    "tag_name": tag.name if tag else None,
                    "metric_key": alert.metric_key,
                    "title": alert.title,
                    "description": alert.description,
                    "observed_value": alert.observed_value,
                    "observed_text": alert.observed_text,
                    "threshold_value": alert.threshold_value,
                    "threshold_low": alert.threshold_low,
                    "threshold_high": alert.threshold_high,
                    "baseline_value": alert.baseline_value,
                    "unit": alert.unit,
                    "source_timestamp": alert.source_timestamp,
                    "detected_at": alert.detected_at,
                    "acknowledged_at": alert.acknowledged_at,
                    "acknowledged_by_user_id": alert.acknowledged_by_user_id,
                    "assigned_employee_id": alert.assigned_employee_id,
                    "assigned_at": alert.assigned_at,
                    "maintenance_task_id": alert.maintenance_task_id,
                    "copilot_investigation_id": alert.copilot_investigation_id,
                    "resolved_at": alert.resolved_at,
                    "resolved_by_user_id": alert.resolved_by_user_id,
                    "resolution_note": alert.resolution_note,
                    "dedupe_key": alert.dedupe_key,
                    "metadata_json": alert.metadata_json,
                    "created_at": alert.created_at,
                    "updated_at": alert.updated_at,
                }
            )
        return result

    async def list_alerts(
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
    ) -> list[dict[str, Any]]:
        alerts = await self.alerts.list_filtered(
            organization_id=organization_id,
            status=status,
            severity=severity,
            alert_type=alert_type,
            machine_id=machine_id,
            production_line_id=production_line_id,
            start=start,
            end=end,
            limit=limit,
            offset=offset,
        )
        return await self.alert_reads(organization_id=organization_id, alerts=alerts)

    async def _get_alert(self, *, organization_id: str, alert_id: str) -> IndustrialAlert:
        alert = await self.alerts.get(organization_id=organization_id, entity_id=alert_id)
        if alert is None:
            raise NotFoundError("The industrial alert was not found.")
        return alert

    async def create_rule(
        self, *, organization_id: str, payload: AlertRuleCreate, actor_user_id: str
    ) -> IndustrialAlertRule:
        if await self.rules.get_by_key(organization_id=organization_id, key=payload.key):
            raise ConflictError("An alert rule with this key already exists.")
        await require_production_line(
            self.session,
            organization_id=organization_id,
            line_id=payload.production_line_id,
        )
        await require_machine(
            self.session, organization_id=organization_id, machine_id=payload.machine_id
        )
        await require_tag(self.session, organization_id=organization_id, tag_id=payload.tag_id)
        rule = await self.rules.add(
            IndustrialAlertRule(
                organization_id=organization_id,
                **payload.model_dump(mode="json"),
            )
        )
        await self.audit.record(
            organization_id=organization_id,
            action="production.alert_rule.created",
            entity_type="industrial_alert_rule",
            entity_id=rule.id,
            actor_user_id=actor_user_id,
            after={"key": rule.key, "condition": rule.condition_type},
        )
        return rule

    async def list_rules(self, *, organization_id: str) -> list[IndustrialAlertRule]:
        return await self.rules.list(organization_id=organization_id, limit=500)

    async def update_rule(
        self,
        *,
        organization_id: str,
        rule_id: str,
        payload: AlertRuleUpdate,
        actor_user_id: str,
    ) -> IndustrialAlertRule:
        rule = await self.rules.get(organization_id=organization_id, entity_id=rule_id)
        if rule is None:
            raise NotFoundError("The industrial alert rule was not found.")
        values = payload.model_dump(exclude_unset=True, mode="json")
        if "production_line_id" in values:
            await require_production_line(
                self.session, organization_id=organization_id, line_id=values["production_line_id"]
            )
        if "machine_id" in values:
            await require_machine(
                self.session, organization_id=organization_id, machine_id=values["machine_id"]
            )
        if "tag_id" in values:
            await require_tag(
                self.session, organization_id=organization_id, tag_id=values["tag_id"]
            )
        updated = await self.rules.update(rule, values)
        await self.audit.record(
            organization_id=organization_id,
            action="production.alert_rule.updated",
            entity_type="industrial_alert_rule",
            entity_id=updated.id,
            actor_user_id=actor_user_id,
            after={"enabled": updated.enabled, "severity": updated.severity},
        )
        return updated

    async def delete_rule(self, *, organization_id: str, rule_id: str, actor_user_id: str) -> None:
        rule = await self.rules.get(organization_id=organization_id, entity_id=rule_id)
        if rule is None:
            raise NotFoundError("The industrial alert rule was not found.")
        await self.rules.delete(rule)
        await self.audit.record(
            organization_id=organization_id,
            action="production.alert_rule.deleted",
            entity_type="industrial_alert_rule",
            entity_id=rule_id,
            actor_user_id=actor_user_id,
        )

    async def create_target(
        self, *, organization_id: str, payload: ProductionTargetCreate, actor_user_id: str
    ) -> ProductionTarget:
        await require_production_line(
            self.session,
            organization_id=organization_id,
            line_id=payload.production_line_id,
        )
        await require_machine(
            self.session, organization_id=organization_id, machine_id=payload.machine_id
        )
        target = await self.targets.add(
            ProductionTarget(organization_id=organization_id, **payload.model_dump())
        )
        await self.audit.record(
            organization_id=organization_id,
            action="production.target.created",
            entity_type="production_target",
            entity_id=target.id,
            actor_user_id=actor_user_id,
            after={"target_value": target.target_value, "period": target.period},
        )
        return target

    async def list_targets(self, *, organization_id: str) -> list[ProductionTarget]:
        return await self.targets.list(organization_id=organization_id, limit=500)

    async def delete_target(
        self, *, organization_id: str, target_id: str, actor_user_id: str
    ) -> None:
        target = await self.targets.get(organization_id=organization_id, entity_id=target_id)
        if target is None:
            raise NotFoundError("The production target was not found.")
        await self.targets.delete(target)
        await self.audit.record(
            organization_id=organization_id,
            action="production.target.deleted",
            entity_type="production_target",
            entity_id=target_id,
            actor_user_id=actor_user_id,
        )

    async def create_downtime(
        self, *, organization_id: str, payload: DowntimeEventCreate, actor_user_id: str
    ) -> DowntimeEvent:
        await require_production_line(
            self.session,
            organization_id=organization_id,
            line_id=payload.production_line_id,
        )
        await require_machine(
            self.session, organization_id=organization_id, machine_id=payload.machine_id
        )
        event = await self.downtime.add(
            DowntimeEvent(
                organization_id=organization_id,
                created_by_user_id=actor_user_id,
                **payload.model_dump(),
            )
        )
        await self.audit.record(
            organization_id=organization_id,
            action="production.downtime.created",
            entity_type="downtime_event",
            entity_id=event.id,
            actor_user_id=actor_user_id,
            after={"is_reliable": event.is_reliable, "reason_code": event.reason_code},
        )
        return event

    async def list_downtime(
        self,
        *,
        organization_id: str,
        start: datetime | None = None,
        end: datetime | None = None,
        production_line_id: str | None = None,
        machine_id: str | None = None,
    ) -> list[DowntimeEvent]:
        start, end = self.resolve_range(start, end)
        return await self.downtime.list_overlapping(
            organization_id=organization_id,
            start=start,
            end=end,
            production_line_id=production_line_id,
            machine_id=machine_id,
            reliable_only=False,
        )

    async def _create_alert(
        self,
        *,
        organization_id: str,
        alert_type: AlertType,
        severity: str,
        source: str,
        title: str,
        dedupe_key: str,
        detected_at: datetime,
        description: str | None = None,
        machine_id: str | None = None,
        production_line_id: str | None = None,
        tag_id: str | None = None,
        metric_key: str | None = None,
        observed_value: float | None = None,
        observed_text: str | None = None,
        threshold_value: float | None = None,
        threshold_low: float | None = None,
        threshold_high: float | None = None,
        baseline_value: float | None = None,
        unit: str | None = None,
        source_timestamp: datetime | None = None,
        rule_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> IndustrialAlert | None:
        existing = await self.alerts.find_open_by_dedupe(
            organization_id=organization_id, dedupe_key=dedupe_key
        )
        if existing is not None:
            return None
        alert = await self.alerts.add(
            IndustrialAlert(
                organization_id=organization_id,
                rule_id=rule_id,
                production_line_id=production_line_id,
                machine_id=machine_id,
                tag_id=tag_id,
                alert_type=alert_type.value,
                severity=self._normalise_severity(severity),
                status=AlertStatus.OPEN.value,
                source=source,
                metric_key=metric_key,
                title=title,
                description=description,
                observed_value=observed_value,
                observed_text=observed_text,
                threshold_value=threshold_value,
                threshold_low=threshold_low,
                threshold_high=threshold_high,
                baseline_value=baseline_value,
                unit=unit,
                source_timestamp=source_timestamp,
                detected_at=detected_at,
                dedupe_key=dedupe_key,
                metadata_json=metadata or {},
            )
        )
        await self.audit.record(
            organization_id=organization_id,
            action="production.alert.created",
            entity_type="industrial_alert",
            entity_id=alert.id,
            actor_user_id=None,
            after={
                "alert_type": alert.alert_type,
                "severity": alert.severity,
                "source": alert.source,
            },
        )
        return alert

    async def _evaluate_rule(
        self,
        *,
        organization_id: str,
        rule: IndustrialAlertRule,
        tags: list[IndustrialTag],
        machines: list[Machine],
        latest: dict[str, SensorReading],
        now: datetime,
    ) -> list[IndustrialAlert]:
        created: list[IndustrialAlert] = []
        scoped_tags = tags
        if rule.machine_id:
            scoped_tags = [tag for tag in scoped_tags if tag.machine_id == rule.machine_id]
        if rule.production_line_id:
            scoped_tags = [
                tag for tag in scoped_tags if tag.production_line_id == rule.production_line_id
            ]
        if rule.tag_id:
            scoped_tags = [tag for tag in scoped_tags if tag.id == rule.tag_id]
        if rule.metric_key:
            scoped_tags = [
                tag for tag in scoped_tags if metric_for_tag(tag).value == rule.metric_key
            ]
        condition = rule.condition_type
        severity = self._normalise_severity(rule.severity)
        if condition in {AlertCondition.STALE.value, AlertCondition.MISSING.value}:
            for tag in scoped_tags:
                reading = latest.get(tag.id)
                stale_seconds = rule.stale_after_seconds or self._stale_seconds(tag)
                if condition == AlertCondition.MISSING.value:
                    if reading is not None:
                        continue
                    observed = None
                    description = "No reading has been received for this tag."
                else:
                    if reading is not None and reading.recorded_at >= now - timedelta(
                        seconds=stale_seconds
                    ):
                        continue
                    observed = (
                        (now - reading.recorded_at).total_seconds() if reading is not None else None
                    )
                    description = (
                        f"The latest reading is older than {stale_seconds} seconds."
                        if reading is not None
                        else "No reading has been received for this tag."
                    )
                alert = await self._create_alert(
                    organization_id=organization_id,
                    alert_type=AlertType.STALE_READING,
                    severity=severity,
                    source="configured_rule",
                    title=f"{rule.name}: {tag.name}",
                    description=description,
                    dedupe_key=f"rule:{rule.id}:{tag.id}",
                    detected_at=now,
                    machine_id=tag.machine_id,
                    production_line_id=tag.production_line_id,
                    tag_id=tag.id,
                    metric_key=metric_for_tag(tag).value,
                    observed_value=observed,
                    threshold_value=float(stale_seconds),
                    unit="seconds",
                    source_timestamp=reading.recorded_at if reading else None,
                    rule_id=rule.id,
                )
                if alert:
                    created.append(alert)
            return created
        if condition == AlertCondition.MACHINE_STATUS.value:
            statuses = rule.metadata_json.get("statuses") if rule.metadata_json else None
            target_statuses = {str(item) for item in (statuses or ["fault", "offline"])}
            scoped_machines = machines
            if rule.machine_id:
                scoped_machines = [item for item in scoped_machines if item.id == rule.machine_id]
            if rule.production_line_id:
                scoped_machines = [
                    item
                    for item in scoped_machines
                    if item.production_line_id == rule.production_line_id
                ]
            for machine in scoped_machines:
                status = (
                    machine.status.value
                    if hasattr(machine.status, "value")
                    else str(machine.status)
                )
                if status not in target_statuses:
                    continue
                alert = await self._create_alert(
                    organization_id=organization_id,
                    alert_type=AlertType.OPERATIONAL_RULE,
                    severity=severity,
                    source="operational_rule",
                    title=f"{rule.name}: {machine.name}",
                    description=f"Machine state is {status}.",
                    dedupe_key=f"rule:{rule.id}:{machine.id}",
                    detected_at=now,
                    machine_id=machine.id,
                    production_line_id=machine.production_line_id,
                    metric_key="machine_status",
                    observed_text=status,
                    rule_id=rule.id,
                )
                if alert:
                    created.append(alert)
            return created
        if condition == AlertCondition.BELOW_TARGET.value:
            line_ids = {tag.production_line_id for tag in scoped_tags if tag.production_line_id}
            if rule.production_line_id:
                line_ids = {rule.production_line_id}
            for line_id in line_ids:
                line_tags = [tag for tag in tags if tag.production_line_id == line_id]
                start = now - timedelta(minutes=rule.window_minutes)
                output = await self._output_for_tags(
                    organization_id=organization_id, tags=line_tags, start=start, end=now
                )
                target = await self._find_target(
                    organization_id=organization_id,
                    production_line_id=line_id,
                    machine_id=None,
                    metric_key=rule.metric_key or "production_count",
                    period=(rule.metadata_json or {}).get("target_period", "daily"),
                    at=now,
                )
                threshold = rule.threshold_value or (target.target_value if target else None)
                if threshold is None or output["value"] is None or output["value"] >= threshold:
                    continue
                alert = await self._create_alert(
                    organization_id=organization_id,
                    alert_type=AlertType.OPERATIONAL_RULE,
                    severity=severity,
                    source="operational_rule",
                    title=f"{rule.name}: production below target",
                    description="Actual output is below the configured target.",
                    dedupe_key=f"rule:{rule.id}:{line_id}",
                    detected_at=now,
                    production_line_id=line_id,
                    metric_key="production_count",
                    observed_value=output["value"],
                    threshold_value=threshold,
                    unit=output["unit"],
                    source_timestamp=output["source_timestamp"],
                    rule_id=rule.id,
                )
                if alert:
                    created.append(alert)
            return created
        if condition == AlertCondition.DOWNTIME_EXCEEDS.value:
            start = now - timedelta(minutes=rule.window_minutes)
            events = await self.downtime.list_overlapping(
                organization_id=organization_id,
                start=start,
                end=now,
                production_line_id=rule.production_line_id,
                machine_id=rule.machine_id,
                reliable_only=True,
            )
            if not events:
                return created
            seconds = self._overlap_seconds(events, start, now)
            threshold = rule.threshold_value or 0
            if seconds <= threshold:
                return created
            alert = await self._create_alert(
                organization_id=organization_id,
                alert_type=AlertType.OPERATIONAL_RULE,
                severity=severity,
                source="operational_rule",
                title=rule.name,
                description="Reliable downtime exceeds the configured threshold.",
                dedupe_key=f"rule:{rule.id}:downtime",
                detected_at=now,
                machine_id=rule.machine_id,
                production_line_id=rule.production_line_id,
                metric_key="downtime",
                observed_value=round(seconds / 60, 2),
                threshold_value=round(threshold / 60, 2),
                unit="minutes",
                rule_id=rule.id,
            )
            if alert:
                created.append(alert)
            return created
        for tag in scoped_tags:
            reading = latest.get(tag.id)
            if reading is None or reading.value_float is None:
                continue
            value = float(reading.value_float)
            triggered = False
            if condition == AlertCondition.ABOVE.value and rule.threshold_value is not None:
                triggered = value > rule.threshold_value
            elif condition == AlertCondition.BELOW.value and rule.threshold_value is not None:
                triggered = value < rule.threshold_value
            elif condition == AlertCondition.OUTSIDE_RANGE.value:
                triggered = (rule.threshold_low is not None and value < rule.threshold_low) or (
                    rule.threshold_high is not None and value > rule.threshold_high
                )
            if not triggered:
                continue
            alert = await self._create_alert(
                organization_id=organization_id,
                alert_type=AlertType(rule.alert_type)
                if rule.alert_type in {item.value for item in AlertType}
                else AlertType.THRESHOLD,
                severity=severity,
                source="configured_threshold",
                title=f"{rule.name}: {tag.name}",
                description=f"{tag.name} is outside its configured threshold.",
                dedupe_key=f"rule:{rule.id}:{tag.id}",
                detected_at=now,
                machine_id=tag.machine_id,
                production_line_id=tag.production_line_id,
                tag_id=tag.id,
                metric_key=metric_for_tag(tag).value,
                observed_value=value,
                threshold_value=rule.threshold_value,
                threshold_low=rule.threshold_low,
                threshold_high=rule.threshold_high,
                unit=tag.unit,
                source_timestamp=reading.recorded_at,
                rule_id=rule.id,
            )
            if alert:
                created.append(alert)
        return created

    async def evaluate_alerts(
        self, *, organization_id: str, actor_user_id: str | None = None
    ) -> list[IndustrialAlert]:
        if not self.settings.production_enabled:
            return []
        now = utcnow()
        _lines, machines, tags, latest = await self._load_context(
            organization_id=organization_id, now=now
        )
        created: list[IndustrialAlert] = []
        rules = await self.rules.list_enabled(organization_id=organization_id)
        for rule in rules:
            created.extend(
                await self._evaluate_rule(
                    organization_id=organization_id,
                    rule=rule,
                    tags=tags,
                    machines=machines,
                    latest=latest,
                    now=now,
                )
            )
            rule.last_evaluated_at = now
            if created:
                rule.last_triggered_at = now
        findings = list(
            (
                await self.session.execute(
                    select(MLFinding)
                    .where(
                        MLFinding.organization_id == organization_id,
                        MLFinding.status.in_(("open", "acknowledged")),
                        MLFinding.detected_at
                        >= now - timedelta(hours=self.settings.production_ml_alert_lookback_hours),
                    )
                    .order_by(MLFinding.detected_at.desc())
                    .limit(200)
                )
            )
            .scalars()
            .all()
        )
        for finding in findings:
            alert = await self._create_alert(
                organization_id=organization_id,
                alert_type=AlertType.ML_ANOMALY,
                severity=normalize_ml_severity(finding.severity),
                source="ml_finding",
                title=(
                    f"ML {finding.finding_type.replace('_', ' ')}: "
                    f"{finding.sensor_name or 'machine signal'}"
                ),
                description=finding.confidence_note or finding.limitations or None,
                dedupe_key=f"ml:{finding.id}",
                detected_at=finding.detected_at,
                machine_id=finding.machine_id,
                tag_id=finding.tag_id,
                metric_key=finding.sensor_name or finding.finding_type,
                observed_value=finding.score,
                baseline_value=(finding.evidence_json or {}).get("baseline"),
                source_timestamp=finding.detected_at,
                metadata={
                    "finding_id": finding.id,
                    "finding_type": finding.finding_type,
                    "model_name": finding.model_name,
                    "model_version": finding.model_version,
                    "synthetic": finding.synthetic,
                },
            )
            if alert:
                created.append(alert)
        if self.settings.production_quality_alert_enabled:
            for tag in tags:
                reading = latest.get(tag.id)
                if reading is None:
                    continue
                quality = (
                    reading.quality.value
                    if hasattr(reading.quality, "value")
                    else str(reading.quality)
                )
                if quality not in {ReadingQuality.BAD.value, ReadingQuality.UNCERTAIN.value}:
                    continue
                alert = await self._create_alert(
                    organization_id=organization_id,
                    alert_type=AlertType.DATA_QUALITY,
                    severity=AlertSeverity.HIGH.value
                    if quality == ReadingQuality.BAD.value
                    else AlertSeverity.MEDIUM.value,
                    source="telemetry_quality",
                    title=f"Data quality {quality}: {tag.name}",
                    description="The latest source reading is not good quality.",
                    dedupe_key=f"quality:{tag.id}:{quality}",
                    detected_at=now,
                    machine_id=tag.machine_id,
                    production_line_id=tag.production_line_id,
                    tag_id=tag.id,
                    metric_key=metric_for_tag(tag).value,
                    observed_text=quality,
                    source_timestamp=reading.recorded_at,
                )
                if alert:
                    created.append(alert)
        for tag in tags:
            reading = latest.get(tag.id)
            if reading is not None and not self._is_stale(tag, reading, now):
                continue
            stale_seconds = self._stale_seconds(tag)
            alert = await self._create_alert(
                organization_id=organization_id,
                alert_type=AlertType.STALE_READING,
                severity=AlertSeverity.MEDIUM.value,
                source="telemetry_freshness",
                title=f"Stale reading: {tag.name}",
                description=(
                    f"No reading has been received for {stale_seconds} seconds."
                    if reading is None
                    else "The latest source reading is older than the freshness window."
                ),
                dedupe_key=f"stale:{tag.id}",
                detected_at=now,
                machine_id=tag.machine_id,
                production_line_id=tag.production_line_id,
                tag_id=tag.id,
                metric_key=metric_for_tag(tag).value,
                observed_value=(
                    round((now - reading.recorded_at).total_seconds(), 2)
                    if reading is not None
                    else None
                ),
                threshold_value=float(stale_seconds),
                unit="seconds",
                source_timestamp=reading.recorded_at if reading else None,
            )
            if alert:
                created.append(alert)
        await self.session.flush()
        return created

    async def acknowledge_alert(
        self, *, organization_id: str, alert_id: str, actor_user_id: str
    ) -> IndustrialAlert:
        alert = await self._get_alert(organization_id=organization_id, alert_id=alert_id)
        if alert.status in {AlertStatus.RESOLVED.value, AlertStatus.DISMISSED.value}:
            raise BadRequestError("A closed alert cannot be acknowledged.")
        if alert.status == AlertStatus.ACKNOWLEDGED.value:
            return alert
        alert.status = AlertStatus.ACKNOWLEDGED.value
        alert.acknowledged_at = utcnow()
        alert.acknowledged_by_user_id = actor_user_id
        await self.session.flush()
        await self.session.refresh(alert)
        await self.audit.record(
            organization_id=organization_id,
            action="production.alert.acknowledged",
            entity_type="industrial_alert",
            entity_id=alert.id,
            actor_user_id=actor_user_id,
        )
        return alert

    async def assign_alert(
        self,
        *,
        organization_id: str,
        alert_id: str,
        employee_id: str,
        actor_user_id: str,
    ) -> IndustrialAlert:
        alert = await self._get_alert(organization_id=organization_id, alert_id=alert_id)
        if alert.status in {AlertStatus.RESOLVED.value, AlertStatus.DISMISSED.value}:
            raise BadRequestError("A closed alert cannot be assigned.")
        await require_employee(
            self.session, organization_id=organization_id, employee_id=employee_id
        )
        alert.assigned_employee_id = employee_id
        alert.assigned_at = utcnow()
        await self.session.flush()
        await self.session.refresh(alert)
        await self.notifications.notify_assignment(
            organization_id=organization_id,
            item_type="industrial_alert",
            item_id=alert.id,
            title=alert.title,
            assigned_employee_id=employee_id,
            actor_user_id=actor_user_id,
        )
        await self.audit.record(
            organization_id=organization_id,
            action="production.alert.assigned",
            entity_type="industrial_alert",
            entity_id=alert.id,
            actor_user_id=actor_user_id,
            after={"employee_id": employee_id},
        )
        return alert

    async def resolve_alert(
        self,
        *,
        organization_id: str,
        alert_id: str,
        actor_user_id: str,
        resolution_note: str | None,
    ) -> IndustrialAlert:
        alert = await self._get_alert(organization_id=organization_id, alert_id=alert_id)
        if alert.status == AlertStatus.RESOLVED.value:
            return alert
        alert.status = AlertStatus.RESOLVED.value
        alert.resolved_at = utcnow()
        alert.resolved_by_user_id = actor_user_id
        alert.resolution_note = resolution_note
        await self.session.flush()
        await self.session.refresh(alert)
        await self.audit.record(
            organization_id=organization_id,
            action="production.alert.resolved",
            entity_type="industrial_alert",
            entity_id=alert.id,
            actor_user_id=actor_user_id,
            after={"resolution_note": resolution_note},
        )
        return alert

    async def create_maintenance_task(
        self,
        *,
        organization_id: str,
        alert_id: str,
        payload: AlertMaintenanceTaskCreate,
        actor_user_id: str,
    ) -> Task:
        alert = await self._get_alert(organization_id=organization_id, alert_id=alert_id)
        if alert.maintenance_task_id:
            existing = await TaskRepository(self.session).get(
                organization_id=organization_id, entity_id=alert.maintenance_task_id
            )
            if existing is not None:
                return existing
        priority = {
            AlertSeverity.CRITICAL.value: WorkItemPriority.URGENT,
            AlertSeverity.HIGH.value: WorkItemPriority.HIGH,
            AlertSeverity.MEDIUM.value: WorkItemPriority.NORMAL,
            AlertSeverity.LOW.value: WorkItemPriority.LOW,
            AlertSeverity.INFO.value: WorkItemPriority.LOW,
        }.get(alert.severity, WorkItemPriority.NORMAL)
        task = await TaskService(self.session).create(
            organization_id=organization_id,
            created_by_user_id=actor_user_id,
            payload=TaskCreate(
                title=payload.title or f"Maintenance: {alert.title}"[:255],
                description=payload.description
                or (
                    f"Created from industrial alert {alert.id}. "
                    f"Observed value: {alert.observed_value}; "
                    f"threshold: {alert.threshold_value}."
                ),
                priority=priority,
                category="maintenance",
                assigned_employee_id=payload.assigned_employee_id,
                due_at=payload.due_at,
                metadata_json={
                    "industrial_alert_id": alert.id,
                    "machine_id": alert.machine_id,
                    "production_line_id": alert.production_line_id,
                },
            ),
        )
        alert.maintenance_task_id = task.id
        if alert.status == AlertStatus.OPEN.value:
            alert.status = AlertStatus.ACKNOWLEDGED.value
            alert.acknowledged_at = utcnow()
            alert.acknowledged_by_user_id = actor_user_id
        await self.session.flush()
        await self.session.refresh(alert)
        await self.audit.record(
            organization_id=organization_id,
            action="production.alert.maintenance_task_created",
            entity_type="industrial_alert",
            entity_id=alert.id,
            actor_user_id=actor_user_id,
            after={"task_id": task.id},
        )
        return task

    async def link_investigation(
        self,
        *,
        organization_id: str,
        alert_id: str,
        investigation_id: str,
        actor_user_id: str,
    ) -> IndustrialAlert:
        alert = await self._get_alert(organization_id=organization_id, alert_id=alert_id)
        investigation = await CopilotInvestigationRepository(self.session).get(
            organization_id=organization_id, entity_id=investigation_id
        )
        if investigation is None:
            raise NotFoundError("The Copilot investigation was not found.")
        alert.copilot_investigation_id = investigation.id
        await self.session.flush()
        await self.session.refresh(alert)
        await self.audit.record(
            organization_id=organization_id,
            action="production.alert.investigation_linked",
            entity_type="industrial_alert",
            entity_id=alert.id,
            actor_user_id=actor_user_id,
            after={"investigation_id": investigation.id},
        )
        return alert

    async def create_investigation(
        self,
        *,
        organization_id: str,
        alert_id: str,
        actor_user_id: str,
        permissions: set[str] | frozenset[str],
        question: str | None = None,
    ) -> IndustrialAlert:
        if COPILOT_USE not in permissions:
            raise ForbiddenError("You do not have permission to run Copilot investigations.")
        alert = await self._get_alert(organization_id=organization_id, alert_id=alert_id)
        prompt = question or (
            f"Investigate industrial alert {alert.title}. "
            f"Observed value {alert.observed_value} {alert.unit or ''}; "
            f"threshold {alert.threshold_value}. Identify the likely cause, "
            "the evidence, and the next checks."
        )
        result = await CopilotInvestigationService(self.session, self.settings).investigate(
            organization_id=organization_id,
            user_id=actor_user_id,
            question=prompt,
            permissions=tuple(permissions),
            asset_id=alert.machine_id,
            production_line_id=alert.production_line_id,
            start=alert.source_timestamp or alert.detected_at - timedelta(hours=1),
            end=utcnow(),
        )
        alert.copilot_investigation_id = result.investigation_id
        await self.session.flush()
        await self.session.refresh(alert)
        await self.audit.record(
            organization_id=organization_id,
            action="production.alert.investigation_created",
            entity_type="industrial_alert",
            entity_id=alert.id,
            actor_user_id=actor_user_id,
            after={"investigation_id": result.investigation_id},
        )
        return alert

    async def _report_payload(
        self,
        *,
        organization_id: str,
        report_type: ReportType,
        start: datetime,
        end: datetime,
        production_line_id: str | None,
        machine_id: str | None,
        investigation_id: str | None,
    ) -> dict[str, Any]:
        if report_type == ReportType.INVESTIGATION_SUMMARY:
            investigation = await CopilotInvestigationRepository(self.session).get(
                organization_id=organization_id, entity_id=investigation_id or ""
            )
            if investigation is None:
                raise NotFoundError("The Copilot investigation was not found.")
            return {
                "data_status": DataStatus.OK.value,
                "limitations": investigation.limitations,
                "investigation": {
                    "id": investigation.id,
                    "question": investigation.question,
                    "intent": investigation.intent,
                    "status": investigation.status,
                    "summary": investigation.summary,
                    "observed_facts": investigation.observed_facts,
                    "calculations": investigation.calculations,
                    "ml_findings": investigation.ml_findings,
                    "hypotheses": investigation.hypotheses,
                    "unknowns": investigation.unknowns,
                    "recommended_checks": investigation.recommended_checks,
                    "source_references": investigation.source_references,
                    "confidence": investigation.confidence,
                    "synthetic": investigation.synthetic,
                    "created_at": investigation.created_at.isoformat(),
                },
            }
        dashboard = await self.dashboard(
            organization_id=organization_id,
            start=start,
            end=end,
            production_line_id=production_line_id,
        )
        machines = [
            item for item in dashboard["machines"] if machine_id is None or item["id"] == machine_id
        ]
        lines = dashboard["lines"]
        alerts = await self.list_alerts(
            organization_id=organization_id,
            production_line_id=production_line_id,
            start=start,
            end=end,
            limit=500,
        )
        if report_type == ReportType.DAILY_PRODUCTION:
            output_kpi = dashboard["kpis"][0]
            return {
                "data_status": output_kpi["status"].value
                if hasattr(output_kpi["status"], "value")
                else str(output_kpi["status"]),
                "limitations": [
                    "Output uses mapped production-count tags and their configured aggregation.",
                    "Target versus actual is shown only where an active target exists.",
                ],
                "kpis": dashboard["kpis"],
                "lines": lines,
                "output_trend": dashboard["output_trend"],
                "alerts": alerts[:20],
            }
        if report_type == ReportType.SHIFT_PERFORMANCE:
            shift_trend = await self.trend(
                organization_id=organization_id,
                start=start,
                end=end,
                granularity=TrendGranularity.SHIFT,
                production_line_id=production_line_id,
                metric=ProductionMetric.PRODUCTION_COUNT.value,
            )
            series = shift_trend["series"][0]
            return {
                "data_status": series["status"].value
                if hasattr(series["status"], "value")
                else str(series["status"]),
                "limitations": [
                    "Shift boundaries use the configured production_shift_hours setting.",
                    "A shift without source readings is reported as no_data, never zero.",
                ],
                "shift_trend": series,
                "lines": lines,
                "alerts": alerts[:20],
            }
        if report_type == ReportType.MACHINE_PERFORMANCE:
            return {
                "data_status": "ok" if machines else "no_data",
                "limitations": [
                    "Machine state comes from the asset record.",
                    "Metrics are shown only where a mapped tag has a source reading.",
                ],
                "machines": machines,
                "alerts": [
                    item
                    for item in alerts
                    if item["machine_id"] in {machine["id"] for machine in machines}
                ][:20],
            }
        if report_type == ReportType.DOWNTIME:
            events = await self.downtime.list_overlapping(
                organization_id=organization_id,
                start=start,
                end=end,
                production_line_id=production_line_id,
                machine_id=machine_id,
                reliable_only=False,
            )
            reliable = [item for item in events if item.is_reliable]
            return {
                "data_status": "ok" if reliable else "unavailable",
                "limitations": [
                    "Downtime is calculated only from recorded downtime events.",
                    "Unreliable events are listed but excluded from totals.",
                ],
                "events": [
                    {
                        "id": item.id,
                        "machine_id": item.machine_id,
                        "production_line_id": item.production_line_id,
                        "started_at": item.started_at.isoformat(),
                        "ended_at": item.ended_at.isoformat() if item.ended_at else None,
                        "reason_code": item.reason_code,
                        "reason": item.reason,
                        "source": item.source,
                        "is_reliable": item.is_reliable,
                    }
                    for item in events
                ],
                "reliable_event_count": len(reliable),
                "downtime_minutes": round(self._overlap_seconds(reliable, start, end) / 60, 2)
                if reliable
                else None,
            }
        if report_type == ReportType.ANOMALY:
            return {
                "data_status": "ok" if dashboard["recent_anomalies"] else "no_data",
                "limitations": [
                    "ML findings are advisory and preserve their confidence and limitations.",
                    "Industrial anomalies are recorded evidence, not inferred downtime.",
                ],
                "anomalies": dashboard["recent_anomalies"],
                "alerts": [
                    item
                    for item in alerts
                    if item["alert_type"]
                    in {
                        AlertType.ML_ANOMALY.value,
                        AlertType.THRESHOLD.value,
                        AlertType.OPERATIONAL_RULE.value,
                    }
                ][:50],
            }
        raise BadRequestError("Unsupported report type.")

    async def generate_report(
        self,
        *,
        organization_id: str,
        payload: ProductionReportCreate,
        actor_user_id: str,
    ) -> ProductionReport:
        await require_production_line(
            self.session,
            organization_id=organization_id,
            line_id=payload.production_line_id,
        )
        await require_machine(
            self.session, organization_id=organization_id, machine_id=payload.machine_id
        )
        start, end = self.resolve_range(payload.period_start, payload.period_end)
        data = await self._report_payload(
            organization_id=organization_id,
            report_type=payload.report_type,
            start=start,
            end=end,
            production_line_id=payload.production_line_id,
            machine_id=payload.machine_id,
            investigation_id=payload.investigation_id,
        )
        labels = {
            ReportType.DAILY_PRODUCTION: "Daily production report",
            ReportType.SHIFT_PERFORMANCE: "Shift performance report",
            ReportType.MACHINE_PERFORMANCE: "Machine performance report",
            ReportType.DOWNTIME: "Downtime report",
            ReportType.ANOMALY: "Anomaly report",
            ReportType.INVESTIGATION_SUMMARY: "Investigation summary",
        }
        report = await self.reports.add(
            ProductionReport(
                organization_id=organization_id,
                report_type=payload.report_type.value,
                title=payload.title or labels[payload.report_type],
                production_line_id=payload.production_line_id,
                machine_id=payload.machine_id,
                investigation_id=payload.investigation_id,
                period_start=start,
                period_end=end,
                status="generated",
                payload_json=jsonable_encoder(data),
                generated_by_user_id=actor_user_id,
                generated_at=utcnow(),
            )
        )
        await self.audit.record(
            organization_id=organization_id,
            action="production.report.generated",
            entity_type="production_report",
            entity_id=report.id,
            actor_user_id=actor_user_id,
            after={"report_type": report.report_type},
        )
        return report

    async def list_reports(
        self, *, organization_id: str, report_type: str | None = None, limit: int = 50
    ) -> list[ProductionReport]:
        return await self.reports.list_filtered(
            organization_id=organization_id, report_type=report_type, limit=limit
        )

    async def get_report(self, *, organization_id: str, report_id: str) -> ProductionReport:
        report = await self.reports.get(organization_id=organization_id, entity_id=report_id)
        if report is None:
            raise NotFoundError("The production report was not found.")
        return report
