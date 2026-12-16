"""Controlled vocabularies for production intelligence."""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class ProductionMetric(StrEnum):
    TEMPERATURE = "temperature"
    PRESSURE = "pressure"
    MOTOR_CURRENT = "motor_current"
    VIBRATION = "vibration"
    CYCLE_TIME = "cycle_time"
    PRODUCTION_COUNT = "production_count"
    GOOD_COUNT = "good_count"
    SCRAP_COUNT = "scrap_count"
    MACHINE_STATUS = "machine_status"
    TARGET_OUTPUT = "target_output"
    OTHER = "other"


class Aggregation(StrEnum):
    AVG = "avg"
    SUM = "sum"
    DELTA = "delta"
    LAST = "last"
    MIN = "min"
    MAX = "max"


class TrendGranularity(StrEnum):
    HOUR = "hour"
    SHIFT = "shift"
    DAY = "day"
    WEEK = "week"


class AlertType(StrEnum):
    THRESHOLD = "threshold"
    ML_ANOMALY = "ml_anomaly"
    DATA_QUALITY = "data_quality"
    STALE_READING = "stale_reading"
    OPERATIONAL_RULE = "operational_rule"


class AlertCondition(StrEnum):
    ABOVE = "above"
    BELOW = "below"
    OUTSIDE_RANGE = "outside_range"
    STALE = "stale"
    MISSING = "missing"
    MACHINE_STATUS = "machine_status"
    BELOW_TARGET = "below_target"
    DOWNTIME_EXCEEDS = "downtime_exceeds"


class AlertStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class AlertSeverity(StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class DataStatus(StrEnum):
    OK = "ok"
    PARTIAL = "partial"
    NO_DATA = "no_data"
    STALE = "stale"
    BAD_QUALITY = "bad_quality"
    UNAVAILABLE = "unavailable"


class ReportType(StrEnum):
    DAILY_PRODUCTION = "daily_production"
    SHIFT_PERFORMANCE = "shift_performance"
    MACHINE_PERFORMANCE = "machine_performance"
    DOWNTIME = "downtime"
    ANOMALY = "anomaly"
    INVESTIGATION_SUMMARY = "investigation_summary"


METRIC_LABELS = {
    ProductionMetric.TEMPERATURE: "Temperature",
    ProductionMetric.PRESSURE: "Pressure",
    ProductionMetric.MOTOR_CURRENT: "Motor current",
    ProductionMetric.VIBRATION: "Vibration",
    ProductionMetric.CYCLE_TIME: "Cycle time",
    ProductionMetric.PRODUCTION_COUNT: "Production count",
    ProductionMetric.GOOD_COUNT: "Good count",
    ProductionMetric.SCRAP_COUNT: "Scrap count",
    ProductionMetric.MACHINE_STATUS: "Machine status",
    ProductionMetric.TARGET_OUTPUT: "Target output",
    ProductionMetric.OTHER: "Other",
}

_COUNT_METRICS = {
    ProductionMetric.PRODUCTION_COUNT,
    ProductionMetric.GOOD_COUNT,
    ProductionMetric.SCRAP_COUNT,
}

_KEYWORDS: tuple[tuple[ProductionMetric, tuple[str, ...]], ...] = (
    (ProductionMetric.MOTOR_CURRENT, ("motor_current", "current", "amp", "amps")),
    (ProductionMetric.TEMPERATURE, ("temperature", "temp", "degc", "degf")),
    (ProductionMetric.PRESSURE, ("pressure", "press", "bar", "psi", "kpa")),
    (ProductionMetric.VIBRATION, ("vibration", "vib", "rms")),
    (ProductionMetric.CYCLE_TIME, ("cycle_time", "cycletime", "cycle", "cycle_seconds")),
    (ProductionMetric.GOOD_COUNT, ("good_count", "goodcount", "good_parts")),
    (ProductionMetric.SCRAP_COUNT, ("scrap_count", "scrap", "reject_count", "rejects")),
    (ProductionMetric.TARGET_OUTPUT, ("target_output", "target", "goal")),
    (
        ProductionMetric.PRODUCTION_COUNT,
        ("production_count", "output", "produced", "count", "parts"),
    ),
    (ProductionMetric.MACHINE_STATUS, ("machine_status", "status", "state")),
)


def metric_for_tag(tag: Any) -> ProductionMetric:
    """Resolve a tag's production role from explicit metadata or its labels."""
    metadata = dict(getattr(tag, "metadata_json", None) or {})
    explicit = str(
        metadata.get("production_metric")
        or metadata.get("metric_role")
        or metadata.get("metric")
        or ""
    ).strip()
    if explicit:
        try:
            return ProductionMetric(explicit)
        except ValueError:
            pass
    text = " ".join(
        str(value or "")
        for value in (
            getattr(tag, "tag_key", ""),
            getattr(tag, "name", ""),
            getattr(tag, "unit", ""),
        )
    ).lower()
    for metric, words in _KEYWORDS:
        if any(word in text for word in words):
            return metric
    return ProductionMetric.OTHER


def aggregation_for_tag(tag: Any, metric: ProductionMetric | None = None) -> Aggregation:
    metadata = dict(getattr(tag, "metadata_json", None) or {})
    explicit = str(metadata.get("aggregation") or "").strip()
    if explicit:
        try:
            return Aggregation(explicit)
        except ValueError:
            pass
    metric = metric or metric_for_tag(tag)
    if metric in _COUNT_METRICS:
        return Aggregation.DELTA
    if metric == ProductionMetric.MACHINE_STATUS:
        return Aggregation.LAST
    return Aggregation.AVG


def severity_rank(severity: str) -> int:
    order = {
        AlertSeverity.INFO.value: 0,
        AlertSeverity.LOW.value: 1,
        AlertSeverity.MEDIUM.value: 2,
        AlertSeverity.HIGH.value: 3,
        AlertSeverity.CRITICAL.value: 4,
    }
    return order.get(severity, 0)


def normalize_ml_severity(value: str | None) -> str:
    mapping = {
        "informational": AlertSeverity.INFO.value,
        "info": AlertSeverity.INFO.value,
        "low": AlertSeverity.LOW.value,
        "medium": AlertSeverity.MEDIUM.value,
        "high": AlertSeverity.HIGH.value,
        "critical": AlertSeverity.CRITICAL.value,
    }
    return mapping.get((value or "").lower(), AlertSeverity.MEDIUM.value)
