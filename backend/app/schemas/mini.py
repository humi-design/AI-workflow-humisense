"""Humisense Mini contracts."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from app.schemas.common import APIModel


class MiniSourceKey(StrEnum):
    ALL = "all"
    EMAIL = "email"
    TEAMS = "teams"
    SLACK = "slack"
    WHATSAPP = "whatsapp"
    PRODUCTION = "production"
    AI_WORKFORCE = "ai_workforce"


class MiniSourceRead(APIModel):
    key: MiniSourceKey
    label: str
    available: bool
    count: int


class MiniSummaryRead(APIModel):
    open_count: int
    resolved_count: int
    needs_attention_count: int
    awaiting_approval_count: int
    production_alert_count: int
    unread_notification_count: int
    notification_badge: int
    current_employee_id: str | None = None
    last_updated_at: datetime | None = None
    generated_at: datetime
    revision: str
    sources: list[MiniSourceRead]


class MiniNotificationKind(StrEnum):
    NEW_WORK = "new_work"
    APPROVAL = "approval"
    AI_RESULT = "ai_result"
    PRODUCTION_ALERT = "production_alert"
    FAILED_AI = "failed_ai"


class MiniNotificationRead(APIModel):
    id: str
    kind: MiniNotificationKind
    title: str
    detail: str | None = None
    href: str
    unread: bool
    created_at: datetime
    entity_type: str | None = None
    entity_id: str | None = None
    notification_id: str | None = None


class MiniNotificationsRead(APIModel):
    items: list[MiniNotificationRead]
    unread_count: int
    generated_at: datetime
