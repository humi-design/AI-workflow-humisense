"""Audit event and notification repositories."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from app.models.enums import NotificationStatus
from app.models.operations import AuditEvent, Notification
from app.repositories.base import BaseRepository


class AuditEventRepository(BaseRepository[AuditEvent]):
    model = AuditEvent

    async def list_filtered(
        self,
        *,
        organization_id: str,
        entity_type: str | None = None,
        entity_id: str | None = None,
        action: str | None = None,
        actor_user_id: str | None = None,
        occurred_from: datetime | None = None,
        occurred_to: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEvent]:
        conditions = [self._tenant_clause(organization_id)]
        if entity_type:
            conditions.append(AuditEvent.entity_type == entity_type)
        if entity_id:
            conditions.append(AuditEvent.entity_id == entity_id)
        if action:
            conditions.append(AuditEvent.action == action)
        if actor_user_id:
            conditions.append(AuditEvent.actor_user_id == actor_user_id)
        if occurred_from:
            conditions.append(AuditEvent.occurred_at >= occurred_from)
        if occurred_to:
            conditions.append(AuditEvent.occurred_at <= occurred_to)
        stmt = (
            select(AuditEvent)
            .where(*conditions)
            .order_by(AuditEvent.occurred_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class NotificationRepository(BaseRepository[Notification]):
    model = Notification

    async def list_for_user(
        self,
        *,
        organization_id: str,
        recipient_user_id: str,
        status: NotificationStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Notification]:
        conditions = [
            self._tenant_clause(organization_id),
            Notification.recipient_user_id == recipient_user_id,
        ]
        if status is not None:
            conditions.append(Notification.status == status)
        stmt = (
            select(Notification)
            .where(*conditions)
            .order_by(Notification.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_for_entity(
        self,
        *,
        organization_id: str,
        entity_type: str,
        entity_id: str,
        limit: int = 100,
    ) -> list[Notification]:
        stmt = (
            select(Notification)
            .where(
                self._tenant_clause(organization_id),
                Notification.entity_type == entity_type,
                Notification.entity_id == entity_id,
            )
            .order_by(Notification.created_at.desc())
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())
