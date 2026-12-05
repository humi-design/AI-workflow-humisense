"""Connector execution history, deliveries and quarantine records."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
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
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin, enum_type
from app.models.enums import (
    ConnectorDeliveryStatus,
    ConnectorQuarantineStatus,
    ConnectorRunStatus,
    ConnectorRunType,
)


class ConnectorRun(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "connector_runs"
    __table_args__ = (
        Index(
            "ix_connector_runs_org_connector_started",
            "organization_id",
            "connector_id",
            "started_at",
        ),
        Index("ix_connector_runs_org_status", "organization_id", "status"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    connector_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_type: Mapped[ConnectorRunType] = mapped_column(
        enum_type(ConnectorRunType), nullable=False
    )
    status: Mapped[ConnectorRunStatus] = mapped_column(
        enum_type(ConnectorRunStatus),
        nullable=False,
        default=ConnectorRunStatus.RUNNING,
        server_default=ConnectorRunStatus.RUNNING.value,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    records_received: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    records_valid: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    records_ingested: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    records_duplicate: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    records_quarantined: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    records_failed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    cursor_before: Mapped[str | None] = mapped_column(String(255), nullable=True)
    cursor_after: Mapped[str | None] = mapped_column(String(255), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class ConnectorDelivery(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "connector_deliveries"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "connector_id",
            "delivery_key",
            name="uq_connector_deliveries_org_connector_key",
        ),
        Index(
            "ix_connector_deliveries_org_connector_status",
            "organization_id",
            "connector_id",
            "status",
        ),
        Index("ix_connector_deliveries_retry", "status", "next_retry_at"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    connector_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("connector_runs.id", ondelete="SET NULL"), nullable=True
    )
    delivery_key: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(80), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(255), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[ConnectorDeliveryStatus] = mapped_column(
        enum_type(ConnectorDeliveryStatus),
        nullable=False,
        default=ConnectorDeliveryStatus.RECEIVED,
        server_default=ConnectorDeliveryStatus.RECEIVED.value,
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source_event_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("source_events.id", ondelete="SET NULL"), nullable=True
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ConnectorQuarantine(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "connector_quarantines"
    __table_args__ = (
        UniqueConstraint("delivery_id", name="uq_connector_quarantines_delivery"),
        Index(
            "ix_connector_quarantines_org_connector_status",
            "organization_id",
            "connector_id",
            "status",
        ),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    connector_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    delivery_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("connector_deliveries.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("connector_runs.id", ondelete="SET NULL"), nullable=True
    )
    error_code: Mapped[str] = mapped_column(String(80), nullable=False)
    error_message: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    status: Mapped[ConnectorQuarantineStatus] = mapped_column(
        enum_type(ConnectorQuarantineStatus),
        nullable=False,
        default=ConnectorQuarantineStatus.OPEN,
        server_default=ConnectorQuarantineStatus.OPEN.value,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
