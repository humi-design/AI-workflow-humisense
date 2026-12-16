"""Layer 13 production intelligence API contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field, model_validator

from app.production.contracts import (
    AlertCondition,
    AlertSeverity,
    AlertStatus,
    AlertType,
    DataStatus,
    ReportType,
    TrendGranularity,
)
from app.schemas.common import APIModel


class ProductionMetricRead(APIModel):
    metric: str
    label: str
    tag_id: str
    tag_key: str
    tag_name: str
    unit: str | None = None
    value: float | None = None
    value_text: str | None = None
    quality: str
    recorded_at: datetime | None = None
    source: str | None = None
    data_origin: str | None = None
    aggregation: str
    is_stale: bool = False
    status: DataStatus = DataStatus.OK
    detail: str | None = None


class MachineMonitorRead(APIModel):
    id: str
    code: str
    name: str
    machine_type: str
    status: str
    production_line_id: str | None = None
    production_line_name: str | None = None
    metrics: dict[str, ProductionMetricRead] = Field(default_factory=dict)
    readings: list[ProductionMetricRead] = Field(default_factory=list)
    quality_summary: dict[str, int] = Field(default_factory=dict)
    last_updated: datetime | None = None
    data_status: DataStatus = DataStatus.NO_DATA
    data_detail: str | None = None


class ProductionValueRead(APIModel):
    key: str
    label: str
    value: float | None = None
    unit: str | None = None
    status: DataStatus = DataStatus.NO_DATA
    detail: str | None = None
    target_value: float | None = None
    achievement_percent: float | None = None
    sample_count: int = 0
    source_timestamp: datetime | None = None


class ProductionLineMonitorRead(APIModel):
    id: str
    code: str
    name: str
    site: str | None = None
    status: str
    machine_count: int
    running_count: int
    output: ProductionValueRead
    utilization: ProductionValueRead
    downtime: ProductionValueRead
    active_alerts: int = 0
    data_status: DataStatus = DataStatus.NO_DATA


class AlertRead(APIModel):
    id: str
    organization_id: str
    rule_id: str | None = None
    alert_type: AlertType
    severity: AlertSeverity
    status: AlertStatus
    source: str
    machine_id: str | None = None
    machine_name: str | None = None
    production_line_id: str | None = None
    production_line_name: str | None = None
    tag_id: str | None = None
    tag_key: str | None = None
    tag_name: str | None = None
    metric_key: str | None = None
    title: str
    description: str | None = None
    observed_value: float | None = None
    observed_text: str | None = None
    threshold_value: float | None = None
    threshold_low: float | None = None
    threshold_high: float | None = None
    baseline_value: float | None = None
    unit: str | None = None
    source_timestamp: datetime | None = None
    detected_at: datetime
    acknowledged_at: datetime | None = None
    acknowledged_by_user_id: str | None = None
    assigned_employee_id: str | None = None
    assigned_at: datetime | None = None
    maintenance_task_id: str | None = None
    copilot_investigation_id: str | None = None
    resolved_at: datetime | None = None
    resolved_by_user_id: str | None = None
    resolution_note: str | None = None
    dedupe_key: str
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class AlertRuleCreate(APIModel):
    key: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=160)
    alert_type: AlertType = AlertType.THRESHOLD
    condition_type: AlertCondition = AlertCondition.ABOVE
    production_line_id: str | None = None
    machine_id: str | None = None
    tag_id: str | None = None
    metric_key: str | None = Field(default=None, max_length=80)
    threshold_value: float | None = None
    threshold_low: float | None = None
    threshold_high: float | None = None
    window_minutes: int = Field(default=15, ge=1, le=10080)
    stale_after_seconds: int | None = Field(default=None, ge=30, le=86400)
    severity: AlertSeverity = AlertSeverity.MEDIUM
    enabled: bool = True
    metadata_json: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _condition_fields(self) -> AlertRuleCreate:
        if self.condition_type == AlertCondition.OUTSIDE_RANGE:
            if self.threshold_low is None and self.threshold_high is None:
                raise ValueError("outside_range requires threshold_low or threshold_high")
        elif self.condition_type in {
            AlertCondition.ABOVE,
            AlertCondition.BELOW,
            AlertCondition.BELOW_TARGET,
            AlertCondition.DOWNTIME_EXCEEDS,
        }:
            if self.threshold_value is None:
                raise ValueError("This condition requires threshold_value")
        if (
            self.condition_type
            in {
                AlertCondition.ABOVE,
                AlertCondition.BELOW,
                AlertCondition.OUTSIDE_RANGE,
                AlertCondition.STALE,
                AlertCondition.MISSING,
            }
            and not self.tag_id
            and not self.metric_key
        ):
            raise ValueError("A tag_id or metric_key is required")
        return self


class AlertRuleUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    alert_type: AlertType | None = None
    condition_type: AlertCondition | None = None
    production_line_id: str | None = None
    machine_id: str | None = None
    tag_id: str | None = None
    metric_key: str | None = Field(default=None, max_length=80)
    threshold_value: float | None = None
    threshold_low: float | None = None
    threshold_high: float | None = None
    window_minutes: int | None = Field(default=None, ge=1, le=10080)
    stale_after_seconds: int | None = Field(default=None, ge=30, le=86400)
    severity: AlertSeverity | None = None
    enabled: bool | None = None
    metadata_json: dict[str, Any] | None = None


class AlertRuleRead(APIModel):
    id: str
    organization_id: str
    key: str
    name: str
    alert_type: AlertType
    condition_type: AlertCondition
    production_line_id: str | None = None
    machine_id: str | None = None
    tag_id: str | None = None
    metric_key: str | None = None
    threshold_value: float | None = None
    threshold_low: float | None = None
    threshold_high: float | None = None
    window_minutes: int
    stale_after_seconds: int | None = None
    severity: AlertSeverity
    enabled: bool
    last_evaluated_at: datetime | None = None
    last_triggered_at: datetime | None = None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class AlertAssign(APIModel):
    employee_id: str


class AlertResolve(APIModel):
    resolution_note: str | None = Field(default=None, max_length=4000)


class AlertMaintenanceTaskCreate(APIModel):
    title: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=8000)
    assigned_employee_id: str | None = None
    due_at: datetime | None = None


class AlertInvestigationLink(APIModel):
    investigation_id: str


class AlertInvestigationCreate(APIModel):
    question: str | None = Field(default=None, max_length=4000)


class AlertEvaluateResponse(APIModel):
    evaluated: int
    created: int
    alerts: list[AlertRead] = Field(default_factory=list)


class ProductionTargetCreate(APIModel):
    production_line_id: str | None = None
    machine_id: str | None = None
    metric_key: str = Field(default="production_count", max_length=80)
    period: Literal["hourly", "shift", "daily", "weekly"] = "daily"
    shift_code: str | None = Field(default=None, max_length=40)
    target_value: float = Field(gt=0)
    unit: str | None = Field(default=None, max_length=32)
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    is_active: bool = True
    metadata_json: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _scope(self) -> ProductionTargetCreate:
        if not self.production_line_id and not self.machine_id:
            raise ValueError("A production_line_id or machine_id is required")
        if self.period == "shift" and not self.shift_code:
            raise ValueError("A shift target requires shift_code")
        return self


class ProductionTargetRead(APIModel):
    id: str
    organization_id: str
    production_line_id: str | None = None
    machine_id: str | None = None
    metric_key: str
    period: str
    shift_code: str | None = None
    target_value: float
    unit: str | None = None
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    is_active: bool
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class DowntimeEventCreate(APIModel):
    production_line_id: str | None = None
    machine_id: str | None = None
    started_at: datetime
    ended_at: datetime | None = None
    reason_code: str | None = Field(default=None, max_length=80)
    reason: str | None = Field(default=None, max_length=4000)
    source: str = Field(default="manual", min_length=1, max_length=80)
    is_reliable: bool = True
    metadata_json: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _range(self) -> DowntimeEventCreate:
        if not self.production_line_id and not self.machine_id:
            raise ValueError("A production_line_id or machine_id is required")
        if self.ended_at is not None and self.ended_at <= self.started_at:
            raise ValueError("ended_at must be after started_at")
        return self


class DowntimeEventRead(APIModel):
    id: str
    organization_id: str
    production_line_id: str | None = None
    machine_id: str | None = None
    started_at: datetime
    ended_at: datetime | None = None
    reason_code: str | None = None
    reason: str | None = None
    source: str
    is_reliable: bool
    created_by_user_id: str | None = None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class TrendPointRead(APIModel):
    bucket_start: datetime
    bucket_end: datetime
    label: str
    value: float | None = None
    sample_count: int = 0
    status: DataStatus = DataStatus.NO_DATA


class TrendSeriesRead(APIModel):
    key: str
    label: str
    metric: str
    unit: str | None = None
    aggregation: str
    granularity: TrendGranularity
    points: list[TrendPointRead] = Field(default_factory=list)
    status: DataStatus = DataStatus.NO_DATA
    detail: str | None = None


class TrendResponse(APIModel):
    start: datetime
    end: datetime
    granularity: TrendGranularity
    series: list[TrendSeriesRead] = Field(default_factory=list)


class ProductionKpiRead(APIModel):
    key: str
    label: str
    value: float | None = None
    display_value: str
    unit: str | None = None
    target_value: float | None = None
    status: DataStatus = DataStatus.NO_DATA
    tone: str = "neutral"
    detail: str | None = None


class RecentAnomalyRead(APIModel):
    id: str
    source: str
    machine_id: str | None = None
    machine_name: str | None = None
    sensor_name: str | None = None
    finding_type: str
    severity: str
    score: float | None = None
    detected_at: datetime
    status: str
    synthetic: bool = False
    detail: str | None = None


class ProductionDashboardRead(APIModel):
    generated_at: datetime
    period_start: datetime
    period_end: datetime
    kpis: list[ProductionKpiRead] = Field(default_factory=list)
    machines: list[MachineMonitorRead] = Field(default_factory=list)
    lines: list[ProductionLineMonitorRead] = Field(default_factory=list)
    active_alerts: list[AlertRead] = Field(default_factory=list)
    recent_anomalies: list[RecentAnomalyRead] = Field(default_factory=list)
    output_trend: TrendSeriesRead | None = None
    report_types: list[str] = Field(default_factory=list)


class ProductionReportCreate(APIModel):
    report_type: ReportType
    period_start: datetime
    period_end: datetime
    production_line_id: str | None = None
    machine_id: str | None = None
    investigation_id: str | None = None
    title: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def _range(self) -> ProductionReportCreate:
        if self.period_start >= self.period_end:
            raise ValueError("period_start must be before period_end")
        if self.report_type == ReportType.INVESTIGATION_SUMMARY and not self.investigation_id:
            raise ValueError("An investigation summary requires investigation_id")
        return self


class ProductionReportRead(APIModel):
    id: str
    organization_id: str
    report_type: ReportType
    title: str
    production_line_id: str | None = None
    machine_id: str | None = None
    investigation_id: str | None = None
    period_start: datetime
    period_end: datetime
    status: str
    payload_json: dict[str, Any]
    generated_by_user_id: str | None = None
    generated_at: datetime
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class ProductionHealthRead(APIModel):
    generated_at: datetime
    line_count: int
    machine_count: int
    tag_count: int
    readings_last_hour: int
    stale_tag_count: int
    open_alert_count: int
    data_status: DataStatus
    detail: str | None = None
