"""Layer 06 API contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field, model_validator

from app.schemas.common import APIModel

AnomalyMethod = Literal["robust_zscore", "ewma", "isolation_forest"]
FindingType = Literal["anomaly", "trend", "forecast_deviation", "drift", "data_quality"]
Severity = Literal["informational", "low", "medium", "high", "critical"]
FeedbackValue = Literal[
    "useful", "false_alarm", "already_known", "requires_investigation", "resolved"
]


class TimeWindowRequest(APIModel):
    machine_id: str | None = Field(default=None, max_length=36)
    tag_id: str | None = Field(default=None, max_length=36)
    start: datetime | None = None
    end: datetime | None = None

    @model_validator(mode="after")
    def _ordered(self) -> TimeWindowRequest:
        if self.start and self.end and self.start >= self.end:
            raise ValueError("start must be before end")
        return self


class AssessmentRequest(TimeWindowRequest):
    objective: Literal[
        "anomaly",
        "production_trend",
        "forecast",
        "quality_prediction",
        "downtime_risk",
        "existing_model",
    ] = "anomaly"
    labelled_rows: int = Field(default=0, ge=0, le=10_000_000)
    positive_labels: int = Field(default=0, ge=0, le=10_000_000)
    negative_labels: int = Field(default=0, ge=0, le=10_000_000)
    existing_model: bool = False


class MethodRecommendationRequest(AssessmentRequest):
    pass


class AnomalyInferenceRequest(TimeWindowRequest):
    method: AnomalyMethod = "robust_zscore"
    model_name: str | None = Field(default=None, max_length=160)


class ForecastInferenceRequest(TimeWindowRequest):
    horizon: int = Field(default=24, ge=1, le=1000)
    model_name: str | None = Field(default=None, max_length=160)


class ClassificationInferenceRequest(TimeWindowRequest):
    model_name: str | None = Field(default=None, max_length=160)


class ProductionInferenceRequest(TimeWindowRequest):
    pass


class FeedbackRequest(APIModel):
    feedback: FeedbackValue
    comment: str | None = Field(default=None, max_length=2000)


class TrainRequest(APIModel):
    model_type: Literal[
        "robust_zscore",
        "ewma",
        "isolation_forest",
        "seasonal_naive",
        "holt_winters",
        "production_forecast",
        "downtime_classifier",
        "quality_classifier",
    ] = "robust_zscore"
    machine_id: str | None = Field(default=None, max_length=36)
    tag_id: str | None = Field(default=None, max_length=36)
    window_days: int = Field(default=7, ge=1, le=3650)
    labelled_rows: int = Field(default=0, ge=0, le=10_000_000)
    positive_labels: int = Field(default=0, ge=0, le=10_000_000)
    negative_labels: int = Field(default=0, ge=0, le=10_000_000)


class PromoteRequest(APIModel):
    target_status: Literal["shadow", "active"]


class FindingListQuery(APIModel):
    machine_id: str | None = None
    site: str | None = None
    production_line_id: str | None = None
    sensor_name: str | None = None
    finding_type: FindingType | None = None
    severity: Severity | None = None
    status: Literal["open", "acknowledged", "resolved"] | None = None
    start: datetime | None = None
    end: datetime | None = None
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0, le=100000)


class CopilotFindingsResponse(APIModel):
    contract_version: str = "1.0"
    advisory_only: bool = True
    findings: list[dict[str, Any]]
    generated_at: datetime
