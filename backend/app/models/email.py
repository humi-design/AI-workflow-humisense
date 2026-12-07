"""Transactional email outbox and delivery logs."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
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
from app.models.enums import EmailDeliveryStatus, EmailOutboxStatus


class EmailOutbox(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A durable email job created in the same transaction as its business action."""

    __tablename__ = "email_outbox"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_email_outbox_idempotency"),
        Index("ix_email_outbox_status_due", "status", "next_attempt_at"),
        Index("ix_email_outbox_user_created", "user_id", "created_at"),
    )

    organization_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    recipient_email: Mapped[str] = mapped_column(String(255), nullable=False)
    template: Mapped[str] = mapped_column(String(80), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    context_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[EmailOutboxStatus] = mapped_column(
        enum_type(EmailOutboxStatus),
        nullable=False,
        default=EmailOutboxStatus.PENDING,
        server_default=EmailOutboxStatus.PENDING.value,
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=5, server_default=text("5")
    )
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    failed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)


class EmailDeliveryLog(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "email_delivery_logs"
    __table_args__ = (Index("ix_email_delivery_logs_outbox", "outbox_id", "created_at"),)

    outbox_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("email_outbox.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[EmailDeliveryStatus] = mapped_column(
        enum_type(EmailDeliveryStatus), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
