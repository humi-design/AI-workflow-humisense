"""Canonical Layer 06 data contracts.

The adapter is the only component that translates Humisense storage into these
structures. Analytics code never queries ORM tables directly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(slots=True)
class SensorPoint:
    timestamp: datetime
    value: float
    quality: str = "good"
    source_reading_id: str | None = None
    data_origin: str = "REAL"


@dataclass(slots=True)
class SensorSeries:
    tag_id: str
    tag_key: str
    sensor_name: str
    machine_id: str | None
    machine_code: str | None
    machine_type: str | None
    production_line_id: str | None
    production_line_code: str | None
    site: str | None
    unit: str | None
    points: list[SensorPoint] = field(default_factory=list)

    @property
    def synthetic(self) -> bool:
        return any(point.data_origin.upper() == "SIMULATED" for point in self.points)

    @property
    def values(self) -> list[float]:
        return [point.value for point in self.points]

    @property
    def timestamps(self) -> list[datetime]:
        return [point.timestamp for point in self.points]


@dataclass(slots=True)
class ProductionPoint:
    timestamp: datetime
    units_produced: float
    units_rejected: float | None
    data_origin: str = "REAL"


@dataclass(slots=True)
class ProductionSeries:
    machine_id: str | None
    machine_code: str | None
    points: list[ProductionPoint] = field(default_factory=list)

    @property
    def synthetic(self) -> bool:
        return any(point.data_origin.upper() == "SIMULATED" for point in self.points)


@dataclass(slots=True)
class MachineScope:
    machine_id: str
    code: str
    name: str
    machine_type: str
    production_line_id: str | None
    production_line_code: str | None
    site: str | None
    tag_count: int = 0


@dataclass(slots=True)
class DatasetProfile:
    observation_count: int
    machine_count: int
    sensor_count: int
    time_start: datetime | None
    time_end: datetime | None
    sampling_interval_seconds: float | None
    missing_percentage: float
    duplicate_percentage: float
    invalid_count: int
    stuck: bool
    stuck_percentage: float
    outlier_count: int
    variance: float | None
    trend_slope: float | None
    seasonality_score: float | None
    distribution: dict[str, Any] = field(default_factory=dict)
    quality_counts: dict[str, int] = field(default_factory=dict)
    labels_available: bool = False
    label_quality: str | None = None
    unit: str | None = None
    synthetic: bool = False
    limitations: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "observation_count": self.observation_count,
            "machine_count": self.machine_count,
            "sensor_count": self.sensor_count,
            "time_start": self.time_start.isoformat() if self.time_start else None,
            "time_end": self.time_end.isoformat() if self.time_end else None,
            "sampling_interval_seconds": self.sampling_interval_seconds,
            "missing_percentage": self.missing_percentage,
            "duplicate_percentage": self.duplicate_percentage,
            "invalid_count": self.invalid_count,
            "stuck": self.stuck,
            "stuck_percentage": self.stuck_percentage,
            "outlier_count": self.outlier_count,
            "variance": self.variance,
            "trend_slope": self.trend_slope,
            "seasonality_score": self.seasonality_score,
            "distribution": self.distribution,
            "quality_counts": self.quality_counts,
            "labels_available": self.labels_available,
            "label_quality": self.label_quality,
            "unit": self.unit,
            "synthetic": self.synthetic,
            "limitations": self.limitations,
        }


@dataclass(slots=True)
class FindingDraft:
    finding_type: str
    severity: str
    machine_id: str | None
    tag_id: str | None
    sensor_name: str | None
    score: float | None
    evidence: dict[str, Any]
    model_name: str | None
    model_version: str | None
    detected_at: datetime
    confidence_note: str
    limitations: str
    synthetic: bool
    dedupe_key: str


@dataclass(slots=True)
class ModelArtifact:
    path: str
    checksum_sha256: str
    size_bytes: int
