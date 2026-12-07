"""Audit event and notification contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.models.enums import ActorType, NotificationStatus
from app.schemas.common import APIModel


class AuditEventRead(APIModel):
    id: str
    organization_id: str | None = None
    actor_user_id: str | None = None
    actor_type: ActorType
    action: str
    entity_type: str
    entity_id: str | None = None
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    ip_address: str | None = None
    user_agent: str | None = None
    request_id: str | None = None
    occurred_at: datetime
    created_at: datetime


class NotificationRead(APIModel):
    id: str
    organization_id: str
    recipient_user_id: str
    notification_type: str
    title: str
    body: str | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    status: NotificationStatus
    read_at: datetime | None = None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class NotificationUpdate(APIModel):
    status: NotificationStatus
