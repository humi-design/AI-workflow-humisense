"""Canary historian discovery, mapping, synchronization and health models."""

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


class CanaryTag(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "canary_tags"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "connector_id",
            "source_tag_id",
            name="uq_canary_tags_org_connector_source",
        ),
        Index(
            "ix_canary_tags_org_connector_selected",
            "organization_id",
            "connector_id",
            "is_selected",
        ),
        Index("ix_canary_tags_org_machine", "organization_id", "machine_id"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    connector_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_tag_id: Mapped[str] = mapped_column(String(500), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    engineering_unit: Mapped[str | None] = mapped_column(String(80), nullable=True)
    node_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    asset_type: Mapped[str | None] = mapped_column(String(160), nullable=True)
    asset_instance: Mapped[str | None] = mapped_column(String(500), nullable=True)
    properties: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    machine_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    production_line_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_lines.id", ondelete="SET NULL"), nullable=True
    )
    mapping_source: Mapped[str | None] = mapped_column(String(40), nullable=True)
    is_selected: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    monitoring_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    expected_interval_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    delayed_after_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stale_after_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_discovered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_source_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_ingested_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_quality_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_quality_description: Mapped[str | None] = mapped_column(String(160), nullable=True)
    last_quality_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    last_freshness: Mapped[str | None] = mapped_column(String(40), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class CanaryAsset(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "canary_assets"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "connector_id",
            "view_name",
            "asset_type",
            "instance_path",
            name="uq_canary_assets_org_connector_instance",
        ),
        Index(
            "ix_canary_assets_org_connector_type", "organization_id", "connector_id", "asset_type"
        ),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    connector_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    view_name: Mapped[str] = mapped_column(String(120), nullable=False)
    asset_type: Mapped[str] = mapped_column(String(100), nullable=False)
    parent_type: Mapped[str | None] = mapped_column(String(160), nullable=True)
    instance_path: Mapped[str] = mapped_column(String(400), nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    machine_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    production_line_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_lines.id", ondelete="SET NULL"), nullable=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class CanarySyncState(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "canary_sync_states"
    __table_args__ = (
        UniqueConstraint("organization_id", "connector_id", name="uq_canary_sync_org_connector"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    connector_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    live_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    paused: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    status: Mapped[str] = mapped_column(
        String(40), nullable=False, default="idle", server_default="idle"
    )
    historical_window_hours: Mapped[int] = mapped_column(
        Integer, nullable=False, default=24, server_default=text("24")
    )
    live_interval_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=15, server_default=text("15")
    )
    checkpoint: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    lock_token: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lock_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_run_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("connector_runs.id", ondelete="SET NULL"), nullable=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class CanaryHealthRecord(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "canary_health_records"
    __table_args__ = (
        Index(
            "ix_canary_health_org_connector_checked",
            "organization_id",
            "connector_id",
            "checked_at",
        ),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    connector_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    authenticated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    views_reachable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    licensed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_category: Mapped[str | None] = mapped_column(String(60), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class CanaryLiveSession(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "canary_live_sessions"
    __table_args__ = (
        UniqueConstraint("organization_id", "connector_id", name="uq_canary_live_org_connector"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    connector_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="AllValues")
    token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    continuation: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class CanaryMappingEvent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "canary_mapping_events"
    __table_args__ = (
        Index(
            "ix_canary_mapping_org_tag_created", "organization_id", "canary_tag_id", "created_at"
        ),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    connector_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("connectors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    canary_tag_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("canary_tags.id", ondelete="CASCADE"), nullable=False, index=True
    )
    previous_machine_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    new_machine_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    previous_line_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    new_line_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
