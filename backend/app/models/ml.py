"""Layer 06 ML intelligence tables.

These tables are owned by the ML engine. They store assessments, cleaned
values, model evaluations, inference provenance, findings, feedback and
training jobs. Source readings are never modified.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class MLDataQualityReport(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ml_data_quality_reports"
    __table_args__ = (
        Index("ix_ml_quality_org_machine", "organization_id", "machine_id"),
        Index("ix_ml_quality_org_tag", "organization_id", "tag_id"),
        Index("ix_ml_quality_org_created", "organization_id", "created_at"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    machine_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    tag_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("industrial_tags.id", ondelete="SET NULL"), nullable=True
    )
    sensor_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    report_type: Mapped[str] = mapped_column(String(60), nullable=False, default="profile")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="suitable")
    window_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    window_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    observation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    missing_percentage: Mapped[float | None] = mapped_column(Float, nullable=True)
    duplicate_percentage: Mapped[float | None] = mapped_column(Float, nullable=True)
    invalid_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stuck: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    outlier_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sampling_interval_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    variance: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    limitations: Mapped[str | None] = mapped_column(Text, nullable=True)


class MLCleanedReading(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ml_cleaned_readings"
    __table_args__ = (
        Index("ix_ml_cleaned_org_tag_time", "organization_id", "tag_id", "observed_at"),
        Index("ix_ml_cleaned_org_machine_time", "organization_id", "machine_id", "observed_at"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tag_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("industrial_tags.id", ondelete="SET NULL"), nullable=True
    )
    machine_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    source_reading_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    original_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    cleaned_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    change_type: Mapped[str] = mapped_column(String(40), nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    cleaning_version: Mapped[str] = mapped_column(String(40), nullable=False, default="1")
    synthetic: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class MLFeatureDefinition(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ml_feature_definitions"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "name", "version", name="uq_ml_feature_org_name_version"
        ),
    )

    organization_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False, default="1")
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class MLModelEvaluation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ml_model_evaluations"
    __table_args__ = (
        Index("ix_ml_eval_org_model", "organization_id", "model_id"),
        Index("ix_ml_eval_org_created", "organization_id", "created_at"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("ml_models.id", ondelete="CASCADE"), nullable=False
    )
    model_version: Mapped[str] = mapped_column(String(40), nullable=False)
    evaluation_type: Mapped[str] = mapped_column(String(60), nullable=False)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    baseline_metrics_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    dataset_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    dataset_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    synthetic: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    passed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class MLModelReferenceDistribution(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ml_model_reference_distributions"
    __table_args__ = (
        Index("ix_ml_ref_org_model_feature", "organization_id", "model_id", "feature_name"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("ml_models.id", ondelete="CASCADE"), nullable=False
    )
    model_version: Mapped[str] = mapped_column(String(40), nullable=False)
    feature_name: Mapped[str] = mapped_column(String(120), nullable=False)
    window_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    window_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    distribution_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class MLInferenceLog(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ml_inference_log"
    __table_args__ = (
        Index("ix_ml_inference_org_created", "organization_id", "created_at"),
        Index("ix_ml_inference_org_model", "organization_id", "model_id"),
        Index("ix_ml_inference_org_machine", "organization_id", "machine_id"),
        Index("ix_ml_inference_request", "request_id"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    machine_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    tag_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("industrial_tags.id", ondelete="SET NULL"), nullable=True
    )
    model_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ml_models.id", ondelete="SET NULL"), nullable=True
    )
    model_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    inference_type: Mapped[str] = mapped_column(String(60), nullable=False)
    input_window_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    input_window_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    feature_schema_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    feature_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    output_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="completed")
    error_category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    synthetic: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )


class MLFinding(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ml_findings"
    __table_args__ = (
        Index("ix_ml_findings_org_status", "organization_id", "status"),
        Index("ix_ml_findings_org_type", "organization_id", "finding_type"),
        Index(
            "ix_ml_findings_org_machine_detected", "organization_id", "machine_id", "detected_at"
        ),
        Index("ix_ml_findings_org_sensor", "organization_id", "sensor_name"),
        Index("ix_ml_findings_org_dedupe", "organization_id", "dedupe_key"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    machine_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    tag_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("industrial_tags.id", ondelete="SET NULL"), nullable=True
    )
    sensor_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    finding_type: Mapped[str] = mapped_column(String(60), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="informational")
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    model_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    confidence_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    limitations: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    synthetic: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    dedupe_key: Mapped[str] = mapped_column(String(255), nullable=False)
    acknowledged_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolved_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MLFindingFeedback(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ml_finding_feedback"
    __table_args__ = (
        Index("ix_ml_feedback_org_finding", "organization_id", "finding_id"),
        Index("ix_ml_feedback_org_created", "organization_id", "created_at"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    finding_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("ml_findings.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    role: Mapped[str | None] = mapped_column(String(40), nullable=True)
    feedback: Mapped[str] = mapped_column(String(40), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)


class MLTrainingJob(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ml_training_jobs"
    __table_args__ = (
        Index("ix_ml_jobs_org_status", "organization_id", "status"),
        Index("ix_ml_jobs_org_created", "organization_id", "created_at"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_name: Mapped[str] = mapped_column(String(160), nullable=False)
    model_type: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="queued")
    requested_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    error_category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class MLSuppressedFinding(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ml_suppressed_findings"
    __table_args__ = (
        Index("ix_ml_suppressed_org_created", "organization_id", "created_at"),
        Index("ix_ml_suppressed_org_dedupe", "organization_id", "dedupe_key"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    machine_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    tag_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    finding_type: Mapped[str] = mapped_column(String(60), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(255), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    suppressed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class MLMethodRecommendation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ml_method_recommendations"
    __table_args__ = (
        Index("ix_ml_recommendations_org_machine", "organization_id", "machine_id"),
        Index("ix_ml_recommendations_org_created", "organization_id", "created_at"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    machine_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    objective: Mapped[str] = mapped_column(String(80), nullable=False)
    dataset_profile_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    recommended_method: Mapped[str | None] = mapped_column(String(80), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    minimum_data_requirement: Mapped[str | None] = mapped_column(String(255), nullable=True)
    suitability: Mapped[str] = mapped_column(String(40), nullable=False)
    expected_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    limitations: Mapped[str | None] = mapped_column(Text, nullable=True)
    training_possible: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
