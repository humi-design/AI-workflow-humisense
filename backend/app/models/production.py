"""Layer 13 production targets, downtime, alerts and reports."""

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


class ProductionTarget(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "production_targets"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "production_line_id",
            "machine_id",
            "metric_key",
            "period",
            "shift_code",
            name="uq_production_targets_scope_metric_period",
        ),
        Index("ix_production_targets_org_line", "organization_id", "production_line_id"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    production_line_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_lines.id", ondelete="CASCADE"), nullable=True
    )
    machine_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="CASCADE"), nullable=True
    )
    metric_key: Mapped[str] = mapped_column(
        String(80), nullable=False, default="production_count", server_default="production_count"
    )
    period: Mapped[str] = mapped_column(
        String(40), nullable=False, default="daily", server_default="daily"
    )
    shift_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    target_value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    effective_from: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class DowntimeEvent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "downtime_events"
    __table_args__ = (
        Index("ix_downtime_events_org_started", "organization_id", "started_at"),
        Index("ix_downtime_events_org_machine", "organization_id", "machine_id", "started_at"),
        Index("ix_downtime_events_org_line", "organization_id", "production_line_id", "started_at"),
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
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reason_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(
        String(80), nullable=False, default="manual", server_default="manual"
    )
    is_reliable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class IndustrialAlertRule(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "industrial_alert_rules"
    __table_args__ = (
        UniqueConstraint("organization_id", "key", name="uq_industrial_alert_rules_org_key"),
        Index("ix_industrial_alert_rules_org_enabled", "organization_id", "enabled"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    alert_type: Mapped[str] = mapped_column(
        String(40), nullable=False, default="threshold", server_default="threshold"
    )
    condition_type: Mapped[str] = mapped_column(
        String(40), nullable=False, default="above", server_default="above"
    )
    production_line_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_lines.id", ondelete="SET NULL"), nullable=True
    )
    machine_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    tag_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("industrial_tags.id", ondelete="SET NULL"), nullable=True
    )
    metric_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    threshold_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    window_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=15, server_default=text("15")
    )
    stale_after_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    severity: Mapped[str] = mapped_column(
        String(20), nullable=False, default="warning", server_default="warning"
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    last_evaluated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_triggered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class IndustrialAlert(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "industrial_alerts"
    __table_args__ = (
        Index("ix_industrial_alerts_org_status", "organization_id", "status"),
        Index("ix_industrial_alerts_org_detected", "organization_id", "detected_at"),
        Index("ix_industrial_alerts_org_machine", "organization_id", "machine_id", "detected_at"),
        Index("ix_industrial_alerts_org_dedupe", "organization_id", "dedupe_key"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rule_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("industrial_alert_rules.id", ondelete="SET NULL"), nullable=True
    )
    production_line_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_lines.id", ondelete="SET NULL"), nullable=True
    )
    machine_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    tag_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("industrial_tags.id", ondelete="SET NULL"), nullable=True
    )
    alert_type: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open", server_default="open"
    )
    source: Mapped[str] = mapped_column(String(80), nullable=False)
    metric_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    observed_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    observed_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    threshold_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    baseline_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_timestamp: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    acknowledged_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    assigned_employee_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    maintenance_task_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True
    )
    copilot_investigation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("copilot_investigations.id", ondelete="SET NULL"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolved_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(255), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class ProductionReport(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "production_reports"
    __table_args__ = (
        Index("ix_production_reports_org_generated", "organization_id", "generated_at"),
        Index("ix_production_reports_org_type", "organization_id", "report_type"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_type: Mapped[str] = mapped_column(String(60), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    production_line_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_lines.id", ondelete="SET NULL"), nullable=True
    )
    machine_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    investigation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("copilot_investigations.id", ondelete="SET NULL"), nullable=True
    )
    period_start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="generated", server_default="generated"
    )
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    generated_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    generated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
