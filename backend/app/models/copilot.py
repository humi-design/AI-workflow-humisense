"""Layer 07 Industrial Copilot records.

Conversations and messages reuse the collaboration tables. These tables store
the copilot-specific investigation, evidence, recommendation and action history.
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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class CopilotInvestigation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "copilot_investigations"
    __table_args__ = (
        Index("ix_copilot_inv_org_user_created", "organization_id", "user_id", "created_at"),
        Index("ix_copilot_inv_org_asset_created", "organization_id", "asset_id", "created_at"),
        Index("ix_copilot_inv_org_conversation", "organization_id", "conversation_id"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    conversation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    message_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("messages.id", ondelete="SET NULL"), nullable=True
    )
    asset_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    production_line_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("production_lines.id", ondelete="SET NULL"), nullable=True
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str] = mapped_column(String(80), nullable=False, default="general")
    status: Mapped[str] = mapped_column(
        String(40), nullable=False, default="completed", server_default="completed"
    )
    time_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    time_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    observed_facts: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    calculations: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    ml_findings: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    hypotheses: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    unknowns: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    limitations: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    recommended_checks: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    source_references: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    suggested_action: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    confidence: Mapped[str | None] = mapped_column(String(20), nullable=True)
    synthetic: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    model_provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class CopilotEvidence(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "copilot_evidence"
    __table_args__ = (
        Index("ix_copilot_evidence_org_investigation", "organization_id", "investigation_id"),
        Index("ix_copilot_evidence_org_source", "organization_id", "source_type"),
        Index("ix_copilot_evidence_evidence_id", "evidence_id"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    investigation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("copilot_investigations.id", ondelete="CASCADE"), nullable=False
    )
    evidence_id: Mapped[str] = mapped_column(String(120), nullable=False)
    source_type: Mapped[str] = mapped_column(String(60), nullable=False)
    source_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    asset_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    tag_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    timestamp: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    observed_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    observed_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    quality: Mapped[str | None] = mapped_column(String(40), nullable=True)
    evidence_category: Mapped[str] = mapped_column(String(60), nullable=False)
    retrieval_timestamp: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    provenance_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    synthetic: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    limitations: Mapped[str] = mapped_column(Text, nullable=False, default="")


class CopilotRecommendation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "copilot_recommendations"
    __table_args__ = (
        Index("ix_copilot_rec_org_investigation", "organization_id", "investigation_id"),
        Index("ix_copilot_rec_org_status", "organization_id", "status"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    investigation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("copilot_investigations.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, default="normal", server_default="normal"
    )
    confidence_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    required_permission: Mapped[str | None] = mapped_column(String(80), nullable=True)
    suggested_owner: Mapped[str | None] = mapped_column(String(160), nullable=True)
    approval_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="proposed", server_default="proposed"
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class CopilotAction(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "copilot_actions"
    __table_args__ = (
        Index("ix_copilot_actions_org_status", "organization_id", "status"),
        Index("ix_copilot_actions_org_created", "organization_id", "created_at"),
        Index("ix_copilot_actions_org_conversation", "organization_id", "conversation_id"),
        Index("ix_copilot_actions_org_approval", "organization_id", "approval_id"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    investigation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("copilot_investigations.id", ondelete="SET NULL"), nullable=True
    )
    created_by_user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    action_type: Mapped[str] = mapped_column(String(60), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(
        String(40), nullable=False, default="draft", server_default="draft"
    )
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, default="normal", server_default="normal"
    )
    assigned_to_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    assigned_team: Mapped[str | None] = mapped_column(String(160), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    task_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True
    )
    approval_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("approvals.id", ondelete="SET NULL"), nullable=True
    )
    approved_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    @property
    def payload(self) -> dict[str, Any]:
        return self.payload_json or {}


class CopilotKnowledgeLink(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Optional asset association for a document used by the Copilot."""

    __tablename__ = "copilot_knowledge_links"
    __table_args__ = (
        Index("ix_copilot_knowledge_org_document", "organization_id", "document_id"),
        Index("ix_copilot_knowledge_org_asset", "organization_id", "asset_id"),
    )

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    asset_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("machines.id", ondelete="SET NULL"), nullable=True
    )
    document_kind: Mapped[str] = mapped_column(
        String(60), nullable=False, default="manual", server_default="manual"
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
