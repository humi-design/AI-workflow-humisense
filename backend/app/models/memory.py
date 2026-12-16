"""Layer 12 organizational memory records, chunks, versions and feedback."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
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
from app.memory.contracts import (
    MemoryAccessScope,
    MemoryVerificationStatus,
)
from app.models.base import (
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class MemoryRecord(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """A source-traceable, permission-scoped unit of organizational memory."""

    __tablename__ = "memory_records"
    __table_args__ = (
        Index("ix_memory_records_org_type", "organization_id", "memory_type"),
        Index("ix_memory_records_org_status", "organization_id", "verification_status"),
        Index("ix_memory_records_org_scope", "organization_id", "access_scope"),
        Index("ix_memory_records_org_source", "organization_id", "source", "source_id"),
        Index("ix_memory_records_org_hash", "organization_id", "content_hash"),
        Index("ix_memory_records_org_updated", "organization_id", "updated_at"),
        Index("ix_memory_records_org_retention", "organization_id", "retention_until"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    memory_type: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(
        String(80), nullable=False, default="manual", server_default="manual"
    )
    source_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_reference: Mapped[str | None] = mapped_column(Text, nullable=True)
    document_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    knowledge_record_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("knowledge_records.id", ondelete="SET NULL"), nullable=True
    )
    access_scope: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default=MemoryAccessScope.ORGANIZATION.value,
        server_default=MemoryAccessScope.ORGANIZATION.value,
    )
    department_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True
    )
    owner_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verification_status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default=MemoryVerificationStatus.UNVERIFIED.value,
        server_default=MemoryVerificationStatus.UNVERIFIED.value,
    )
    verification_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_ai_generated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    duplicate_of_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("memory_records.id", ondelete="SET NULL"), nullable=True
    )
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    retention_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MemoryChunk(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Searchable chunk with a stored vector and a stable source reference."""

    __tablename__ = "memory_chunks"
    __table_args__ = (
        UniqueConstraint("memory_record_id", "chunk_index", name="uq_memory_chunks_record_index"),
        Index("ix_memory_chunks_org_record", "organization_id", "memory_record_id"),
        Index("ix_memory_chunks_org_hash", "organization_id", "content_hash"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    memory_record_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("memory_records.id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    embedding: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    embedding_model: Mapped[str] = mapped_column(
        String(120), nullable=False, default="local-hash-v1", server_default="local-hash-v1"
    )
    section: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_reference: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class MemoryVersion(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Immutable snapshot written on create and every content-bearing update."""

    __tablename__ = "memory_versions"
    __table_args__ = (
        UniqueConstraint("memory_record_id", "version", name="uq_memory_versions_record_version"),
        Index("ix_memory_versions_org_record", "organization_id", "memory_record_id"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    memory_record_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("memory_records.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_reference: Mapped[str | None] = mapped_column(Text, nullable=True)
    change_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class MemoryFeedback(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Employee confirmation, correction or quality signal for a memory record."""

    __tablename__ = "memory_feedback"
    __table_args__ = (
        Index("ix_memory_feedback_org_record", "organization_id", "memory_record_id"),
        Index("ix_memory_feedback_org_status", "organization_id", "status"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    memory_record_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("memory_records.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    feedback_type: Mapped[str] = mapped_column(String(40), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    corrected_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    corrected_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    corrected_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="open", server_default="open"
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class MemoryLearningEvent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Outcome and pattern signals used to improve future retrieval and work."""

    __tablename__ = "memory_learning_events"
    __table_args__ = (
        Index("ix_memory_learning_org_type", "organization_id", "event_type"),
        Index("ix_memory_learning_org_record", "organization_id", "memory_record_id"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    memory_record_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("memory_records.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    outcome: Mapped[str] = mapped_column(String(80), nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    source: Mapped[str | None] = mapped_column(String(80), nullable=True)
    source_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
