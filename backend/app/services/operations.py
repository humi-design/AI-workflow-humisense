"""Audit and notification services."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models.enums import ActorType, MembershipStatus, NotificationStatus
from app.models.operations import AuditEvent, Notification
from app.repositories.base import utcnow
from app.repositories.membership import MembershipRepository
from app.repositories.operations import AuditEventRepository, NotificationRepository
from app.schemas.operations import NotificationUpdate
from app.services.validation import require_user


class AuditService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = AuditEventRepository(session)

    async def record(
        self,
        *,
        organization_id: str | None,
        action: str,
        entity_type: str,
        entity_id: str | None = None,
        actor_user_id: str | None = None,
        actor_type: ActorType = ActorType.USER,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
        request_id: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> AuditEvent:
        if actor_user_id is not None and organization_id is not None:
            membership = await MembershipRepository(self.session).get_by_org_user(
                organization_id=organization_id, user_id=actor_user_id
            )
            if membership is None or membership.status != MembershipStatus.ACTIVE:
                raise NotFoundError("The referenced user was not found.")
        return await self.repo.add(
            AuditEvent(
                organization_id=organization_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                actor_user_id=actor_user_id,
                actor_type=actor_type,
                before=before,
                after=after,
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )

    async def list(
        self,
        *,
        organization_id: str,
        entity_type: str | None = None,
        entity_id: str | None = None,
        action: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEvent]:
        return await self.repo.list_filtered(
            organization_id=organization_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            limit=limit,
            offset=offset,
        )


class NotificationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = NotificationRepository(session)

    async def list_for_user(
        self,
        *,
        organization_id: str,
        recipient_user_id: str,
        status: NotificationStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Notification]:
        return await self.repo.list_for_user(
            organization_id=organization_id,
            recipient_user_id=recipient_user_id,
            status=status,
            limit=limit,
            offset=offset,
        )

    async def update_status(
        self,
        *,
        organization_id: str,
        recipient_user_id: str,
        notification_id: str,
        payload: NotificationUpdate,
    ) -> Notification:
        notification = await self.repo.get(
            organization_id=organization_id, entity_id=notification_id
        )
        if notification is None or notification.recipient_user_id != recipient_user_id:
            raise NotFoundError("The notification was not found.")
        notification.status = payload.status
        if payload.status == NotificationStatus.READ:
            notification.read_at = utcnow()
        await self.session.flush()
        await self.session.refresh(notification)
        return notification

    async def create(
        self,
        *,
        organization_id: str,
        recipient_user_id: str,
        notification_type: str,
        title: str,
        body: str | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> Notification:
        await require_user(
            self.session, organization_id=organization_id, user_id=recipient_user_id
        )
        return await self.repo.add(
            Notification(
                organization_id=organization_id,
                recipient_user_id=recipient_user_id,
                notification_type=notification_type,
                title=title,
                body=body,
                entity_type=entity_type,
                entity_id=entity_id,
                metadata_json=metadata_json or {},
            )
        )
