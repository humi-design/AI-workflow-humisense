"""Production lines, machines, tags, readings, anomalies and recommendations."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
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
from app.models.base import (
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    enum_type,
)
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


class ProductionLine(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "production_lines"
    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_production_lines_org_code"),
        Index("ix_production_lines_org_status", "organization_id", "status"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    site: Mapped[str | None] = mapped_column(String(160), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[ProductionLineStatus] = mapped_column(
        enum_type(ProductionLineStatus),
        nullable=False,
        default=ProductionLineStatus.ACTIVE,
        server_default=ProductionLineStatus.ACTIVE.value,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class Machine(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "machines"
    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_machines_org_code"),
        Index("ix_machines_org_line", "organization_id", "production_line_id"),
        Index("ix_machines_org_status", "organization_id", "status"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    production_line_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_lines.id", ondelete="SET NULL"), nullable=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    machine_type: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[MachineStatus] = mapped_column(
        enum_type(MachineStatus),
        nullable=False,
        default=MachineStatus.IDLE,
        server_default=MachineStatus.IDLE.value,
    )
    manufacturer: Mapped[str | None] = mapped_column(String(120), nullable=True)
    model_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    serial_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    installed_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class IndustrialTag(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "industrial_tags"
    __table_args__ = (
        UniqueConstraint("organization_id", "tag_key", name="uq_industrial_tags_org_key"),
        Index("ix_industrial_tags_org_machine", "organization_id", "machine_id"),
        Index("ix_industrial_tags_org_line", "organization_id", "production_line_id"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    machine_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    production_line_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_lines.id", ondelete="SET NULL"), nullable=True
    )
    tag_key: Mapped[str] = mapped_column(String(160), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_type: Mapped[TagDataType] = mapped_column(enum_type(TagDataType), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sampling_interval_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class SensorReading(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "sensor_readings"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "tag_id",
            "source",
            "source_reading_id",
            name="uq_sensor_readings_org_tag_source_reading",
        ),
        Index("ix_sensor_readings_tag_recorded", "tag_id", "recorded_at"),
        Index("ix_sensor_readings_org_recorded", "organization_id", "recorded_at"),
        Index("ix_sensor_readings_org_source", "organization_id", "source"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tag_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("industrial_tags.id", ondelete="CASCADE"), nullable=False, index=True
    )
    value_float: Mapped[float | None] = mapped_column(Float, nullable=True)
    value_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    value_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    quality: Mapped[ReadingQuality] = mapped_column(
        enum_type(ReadingQuality),
        nullable=False,
        default=ReadingQuality.GOOD,
        server_default=ReadingQuality.GOOD.value,
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ingested_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source: Mapped[str] = mapped_column(
        String(80), nullable=False, default="manual", server_default="manual"
    )
    source_reading_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_timestamp_text: Mapped[str | None] = mapped_column(String(80), nullable=True)
    source_quality_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_quality_description: Mapped[str | None] = mapped_column(String(160), nullable=True)
    source_quality_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    data_origin: Mapped[str] = mapped_column(
        String(20), nullable=False, default="REAL", server_default="REAL"
    )
    is_aggregate: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    aggregate_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    aggregate_interval: Mapped[str | None] = mapped_column(String(40), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class Anomaly(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "anomalies"
    __table_args__ = (
        Index("ix_anomalies_org_status", "organization_id", "status"),
        Index("ix_anomalies_org_detected", "organization_id", "detected_at"),
        Index("ix_anomalies_org_assignee", "organization_id", "assigned_employee_id"),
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
    sensor_reading_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("sensor_readings.id", ondelete="SET NULL"), nullable=True
    )
    assigned_employee_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    anomaly_type: Mapped[str] = mapped_column(String(80), nullable=False)
    severity: Mapped[AnomalySeverity] = mapped_column(
        enum_type(AnomalySeverity), nullable=False, default=AnomalySeverity.MEDIUM
    )
    priority: Mapped[WorkItemPriority] = mapped_column(
        enum_type(WorkItemPriority),
        nullable=False,
        default=WorkItemPriority.NORMAL,
        server_default=WorkItemPriority.NORMAL.value,
    )
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    status: Mapped[AnomalyStatus] = mapped_column(
        enum_type(AnomalyStatus),
        nullable=False,
        default=AnomalyStatus.OPEN,
        server_default=AnomalyStatus.OPEN.value,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolved_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class Recommendation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "recommendations"
    __table_args__ = (
        Index("ix_recommendations_org_status", "organization_id", "status"),
        Index("ix_recommendations_org_created", "organization_id", "created_at"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    anomaly_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("anomalies.id", ondelete="SET NULL"), nullable=True
    )
    machine_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    work_item_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("work_items.id", ondelete="SET NULL"), nullable=True
    )
    ai_execution_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ai_executions.id", ondelete="SET NULL"), nullable=True
    )
    accepted_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendation_type: Mapped[str] = mapped_column(String(80), nullable=False)
    priority: Mapped[WorkItemPriority] = mapped_column(
        enum_type(WorkItemPriority),
        nullable=False,
        default=WorkItemPriority.NORMAL,
        server_default=WorkItemPriority.NORMAL.value,
    )
    status: Mapped[RecommendationStatus] = mapped_column(
        enum_type(RecommendationStatus),
        nullable=False,
        default=RecommendationStatus.PROPOSED,
        server_default=RecommendationStatus.PROPOSED.value,
    )
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    proposed_action: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
