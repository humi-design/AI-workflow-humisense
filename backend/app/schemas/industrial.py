"""Industrial asset, telemetry, anomaly and recommendation contracts."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import Field, model_validator

from app.models.enums import (
    AnomalySeverity,
    AnomalyStatus,
    MachineStatus,
    ProductionLineStatus,
    ReadingQuality,
    RecommendationStatus,
    TagDataType,
    WorkItemPriority,
)
from app.schemas.common import APIModel


class ProductionLineCreate(APIModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)
    site: str | None = Field(default=None, max_length=160)
    description: str | None = None
    status: ProductionLineStatus = ProductionLineStatus.ACTIVE
    is_active: bool = True
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class ProductionLineRead(APIModel):
    id: str
    organization_id: str
    code: str
    name: str
    site: str | None = None
    description: str | None = None
    status: ProductionLineStatus
    is_active: bool
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class MachineCreate(APIModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)
    machine_type: str = Field(min_length=1, max_length=80)
    production_line_id: str | None = None
    status: MachineStatus = MachineStatus.IDLE
    manufacturer: str | None = Field(default=None, max_length=120)
    model_number: str | None = Field(default=None, max_length=120)
    serial_number: str | None = Field(default=None, max_length=120)
    installed_at: date | None = None
    is_active: bool = True
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class MachineRead(APIModel):
    id: str
    organization_id: str
    production_line_id: str | None = None
    code: str
    name: str
    machine_type: str
    status: MachineStatus
    manufacturer: str | None = None
    model_number: str | None = None
    serial_number: str | None = None
    installed_at: date | None = None
    is_active: bool
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class IndustrialTagCreate(APIModel):
    tag_key: str = Field(min_length=1, max_length=160)
    name: str = Field(min_length=1, max_length=160)
    data_type: TagDataType
    machine_id: str | None = None
    production_line_id: str | None = None
    description: str | None = None
    unit: str | None = Field(default=None, max_length=32)
    sampling_interval_seconds: int | None = Field(default=None, ge=1)
    is_active: bool = True
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class IndustrialTagRead(APIModel):
    id: str
    organization_id: str
    machine_id: str | None = None
    production_line_id: str | None = None
    tag_key: str
    name: str
    description: str | None = None
    data_type: TagDataType
    unit: str | None = None
    sampling_interval_seconds: int | None = None
    is_active: bool
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class SensorReadingCreate(APIModel):
    tag_id: str
    value_float: float | None = None
    value_text: str | None = Field(default=None, max_length=255)
    value_json: dict[str, Any] | None = None
    quality: ReadingQuality = ReadingQuality.GOOD
    recorded_at: datetime
    metadata_json: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _require_value(self) -> SensorReadingCreate:
        if self.value_float is None and self.value_text is None and self.value_json is None:
            raise ValueError("One of value_float, value_text or value_json is required")
        return self


class SensorReadingRead(APIModel):
    id: str
    organization_id: str
    tag_id: str
    value_float: float | None = None
    value_text: str | None = None
    value_json: dict[str, Any] | None = None
    quality: ReadingQuality
    recorded_at: datetime
    ingested_at: datetime | None = None
    metadata_json: dict[str, Any]
    created_at: datetime


class SensorAggregateRead(APIModel):
    bucket_start: datetime
    count: int
    avg_value: float | None = None
    min_value: float | None = None
    max_value: float | None = None


class AnomalyCreate(APIModel):
    anomaly_type: str = Field(min_length=1, max_length=80)
    severity: AnomalySeverity = AnomalySeverity.MEDIUM
    detected_at: datetime | None = None
    tag_id: str | None = None
    machine_id: str | None = None
    sensor_reading_id: str | None = None
    score: float | None = Field(default=None, ge=0, le=1)
    description: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class AnomalyUpdate(APIModel):
    status: AnomalyStatus | None = None
    severity: AnomalySeverity | None = None
    description: str | None = None
    metadata_json: dict[str, Any] | None = None


class AnomalyRead(APIModel):
    id: str
    organization_id: str
    tag_id: str | None = None
    machine_id: str | None = None
    sensor_reading_id: str | None = None
    anomaly_type: str
    severity: AnomalySeverity
    score: float | None = None
    detected_at: datetime
    status: AnomalyStatus
    description: str | None = None
    resolved_at: datetime | None = None
    resolved_by_user_id: str | None = None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class RecommendationCreate(APIModel):
    title: str = Field(min_length=1, max_length=255)
    recommendation_type: str = Field(min_length=1, max_length=80)
    description: str | None = None
    priority: WorkItemPriority = WorkItemPriority.NORMAL
    anomaly_id: str | None = None
    machine_id: str | None = None
    work_item_id: str | None = None
    ai_execution_id: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    proposed_action: dict[str, Any] = Field(default_factory=dict)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class RecommendationUpdate(APIModel):
    status: RecommendationStatus | None = None
    priority: WorkItemPriority | None = None
    description: str | None = None
    proposed_action: dict[str, Any] | None = None
    metadata_json: dict[str, Any] | None = None


class RecommendationRead(APIModel):
    id: str
    organization_id: str
    anomaly_id: str | None = None
    machine_id: str | None = None
    work_item_id: str | None = None
    ai_execution_id: str | None = None
    accepted_by_user_id: str | None = None
    title: str
    description: str | None = None
    recommendation_type: str
    priority: WorkItemPriority
    status: RecommendationStatus
    confidence: float | None = None
    proposed_action: dict[str, Any]
    accepted_at: datetime | None = None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime
