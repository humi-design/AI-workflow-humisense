"""Audit and notification services."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import UTC, datetime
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
        actor_user_id: str | None = None,
        occurred_from: datetime | None = None,
        occurred_to: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEvent]:
        return await self.repo.list_filtered(
            organization_id=organization_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            actor_user_id=actor_user_id,
            occurred_from=occurred_from,
            occurred_to=occurred_to,
            limit=limit,
            offset=offset,
        )

    async def export(
        self,
        *,
        organization_id: str,
        export_format: str,
        entity_type: str | None = None,
        entity_id: str | None = None,
        action: str | None = None,
        actor_user_id: str | None = None,
        occurred_from: datetime | None = None,
        occurred_to: datetime | None = None,
        actor_export_user_id: str | None = None,
        request_id: str | None = None,
    ) -> tuple[bytes, str, int, str]:
        if export_format not in {"csv", "json"}:
            raise ValueError("Export format must be csv or json.")
        events = await self.repo.list_filtered(
            organization_id=organization_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            actor_user_id=actor_user_id,
            occurred_from=occurred_from,
            occurred_to=occurred_to,
            limit=10_000,
            offset=0,
        )
        ordered = sorted(events, key=lambda item: (item.occurred_at, item.id))
        rows = [
            {
                "id": event.id,
                "occurred_at": event.occurred_at.isoformat(),
                "actor_type": event.actor_type.value,
                "actor_user_id": event.actor_user_id,
                "action": event.action,
                "entity_type": event.entity_type,
                "entity_id": event.entity_id,
                "request_id": event.request_id,
                "before": event.before,
                "after": event.after,
            }
            for event in ordered
        ]
        digest = hashlib.sha256()
        for row in rows:
            digest.update(
                json.dumps(row, sort_keys=True, separators=(",", ":"), default=str).encode()
            )
        manifest = digest.hexdigest()
        if export_format == "json":
            body = json.dumps(
                {
                    "organization_id": organization_id,
                    "exported_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    "event_count": len(rows),
                    "hash_chain_sha256": manifest,
                    "events": rows,
                },
                indent=2,
                default=str,
            ).encode()
            media_type = "application/json"
        else:
            buffer = io.StringIO()
            writer = csv.DictWriter(
                buffer,
                fieldnames=list(rows[0])
                if rows
                else [
                    "id",
                    "occurred_at",
                    "actor_type",
                    "actor_user_id",
                    "action",
                    "entity_type",
                    "entity_id",
                    "request_id",
                    "before",
                    "after",
                ],
            )
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {
                        **row,
                        "before": json.dumps(row["before"], default=str),
                        "after": json.dumps(row["after"], default=str),
                    }
                )
            body = buffer.getvalue().encode()
            media_type = "text/csv"
        await self.record(
            organization_id=organization_id,
            action="audit.exported",
            entity_type="audit_export",
            actor_user_id=actor_export_user_id,
            after={"format": export_format, "event_count": len(rows), "manifest": manifest},
            request_id=request_id,
        )
        return body, media_type, len(rows), manifest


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
        await require_user(self.session, organization_id=organization_id, user_id=recipient_user_id)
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
