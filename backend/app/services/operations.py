"""Audit and notification services."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models.enums import ActorType, MembershipStatus, NotificationStatus, WorkItemPriority
from app.models.operations import AuditEvent, Notification
from app.models.organization import Organization
from app.models.people import Employee
from app.models.user import User
from app.repositories.base import utcnow
from app.repositories.identity import PermissionRepository
from app.repositories.membership import MembershipRepository
from app.repositories.operations import AuditEventRepository, NotificationRepository
from app.schemas.operations import NotificationUpdate
from app.services.permissions import APPROVAL_DECIDE, WORK_WRITE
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
        result: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuditEvent:
        if actor_user_id is not None and organization_id is not None:
            membership = await MembershipRepository(self.session).get_by_org_user(
                organization_id=organization_id, user_id=actor_user_id
            )
            if membership is None or membership.status != MembershipStatus.ACTIVE:
                raise NotFoundError("The referenced user was not found.")
        # MySQL DATETIME stores whole seconds; keep timestamps strictly increasing per
        # organization so chain order never depends on random UUIDs.
        if organization_id is not None:
            # Serialize chain extension per tenant; otherwise concurrent writers can
            # read the same tail hash and create a fork.
            await self.session.execute(
                select(Organization.id).where(Organization.id == organization_id).with_for_update()
            )
        occurred_at = utcnow().replace(microsecond=0)
        latest = (
            await self.session.execute(
                select(AuditEvent.occurred_at, AuditEvent.event_hash)
                .where(AuditEvent.organization_id == organization_id)
                .order_by(
                    AuditEvent.occurred_at.desc(),
                    AuditEvent.created_at.desc(),
                    AuditEvent.id.desc(),
                )
                .limit(1)
            )
        ).first()
        previous = latest.event_hash if latest else None
        if latest and latest.occurred_at >= occurred_at:
            occurred_at = latest.occurred_at + timedelta(seconds=1)
        event_hash = self._hash_event(
            organization_id=organization_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            actor_user_id=actor_user_id,
            actor_type=actor_type,
            before=before,
            after=after,
            request_id=request_id,
            result=result,
            metadata=metadata or {},
            occurred_at=occurred_at,
            previous_hash=previous,
        )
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
                result=result,
                metadata_json=metadata or {},
                previous_hash=previous,
                event_hash=event_hash,
                occurred_at=occurred_at,
            )
        )

    @staticmethod
    def _hash_event(
        *,
        organization_id: str | None,
        action: str,
        entity_type: str,
        entity_id: str | None,
        actor_user_id: str | None,
        actor_type: ActorType,
        before: dict[str, Any] | None,
        after: dict[str, Any] | None,
        request_id: str | None,
        result: str | None,
        metadata: dict[str, Any],
        occurred_at: datetime,
        previous_hash: str | None,
    ) -> str:
        payload = {
            "organization_id": organization_id,
            "action": action,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "actor_user_id": actor_user_id,
            "actor_type": actor_type.value,
            "before": before,
            "after": after,
            "request_id": request_id,
            "result": result,
            "metadata": metadata,
            "occurred_at": occurred_at.isoformat(),
            "previous_hash": previous_hash,
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()
        ).hexdigest()

    async def verify_chain(
        self, *, organization_id: str | None, limit: int = 10000
    ) -> dict[str, Any]:
        events = list(
            (
                await self.session.execute(
                    select(AuditEvent)
                    .where(AuditEvent.organization_id == organization_id)
                    .order_by(AuditEvent.occurred_at, AuditEvent.created_at, AuditEvent.id)
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        previous = None
        for index, event in enumerate(events):
            if event.previous_hash != previous:
                return {
                    "valid": False,
                    "checked": index,
                    "broken_event_id": event.id,
                    "reason": "previous_hash_mismatch",
                }
            expected = self._hash_event(
                organization_id=event.organization_id,
                action=event.action,
                entity_type=event.entity_type,
                entity_id=event.entity_id,
                actor_user_id=event.actor_user_id,
                actor_type=event.actor_type,
                before=event.before,
                after=event.after,
                request_id=event.request_id,
                result=event.result,
                metadata=event.metadata_json or {},
                occurred_at=event.occurred_at,
                previous_hash=event.previous_hash,
            )
            if expected != event.event_hash:
                return {
                    "valid": False,
                    "checked": index,
                    "broken_event_id": event.id,
                    "reason": "event_hash_mismatch",
                }
            previous = event.event_hash
        return {"valid": True, "checked": len(events), "last_hash": previous}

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

    async def notify_users(
        self,
        *,
        organization_id: str,
        recipient_user_ids: list[str],
        notification_type: str,
        title: str,
        body: str | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        metadata_json: dict[str, Any] | None = None,
        dedupe_key: str | None = None,
    ) -> list[Notification]:
        recipients = sorted({user_id for user_id in recipient_user_ids if user_id})
        if not recipients:
            return []
        existing_keys: set[tuple[str, str]] = set()
        if dedupe_key and entity_type and entity_id:
            existing = await self.repo.list_for_entity(
                organization_id=organization_id,
                entity_type=entity_type,
                entity_id=entity_id,
            )
            existing_keys = {
                (item.recipient_user_id, str((item.metadata_json or {}).get("dedupe_key")))
                for item in existing
            }
        created: list[Notification] = []
        for recipient_user_id in recipients:
            if dedupe_key and (recipient_user_id, dedupe_key) in existing_keys:
                continue
            metadata = dict(metadata_json or {})
            if dedupe_key:
                metadata["dedupe_key"] = dedupe_key
            created.append(
                await self.repo.add(
                    Notification(
                        organization_id=organization_id,
                        recipient_user_id=recipient_user_id,
                        notification_type=notification_type,
                        title=title,
                        body=body,
                        entity_type=entity_type,
                        entity_id=entity_id,
                        metadata_json=metadata,
                    )
                )
            )
        return created

    async def notify_permission(
        self,
        *,
        organization_id: str,
        permission: str,
        notification_type: str,
        title: str,
        body: str | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        metadata_json: dict[str, Any] | None = None,
        dedupe_key: str | None = None,
        exclude_user_ids: set[str] | None = None,
    ) -> list[Notification]:
        user_ids = await PermissionRepository(self.session).user_ids_for_permission(
            organization_id=organization_id, permission_code=permission
        )
        excluded = exclude_user_ids or set()
        return await self.notify_users(
            organization_id=organization_id,
            recipient_user_ids=[user_id for user_id in user_ids if user_id not in excluded],
            notification_type=notification_type,
            title=title,
            body=body,
            entity_type=entity_type,
            entity_id=entity_id,
            metadata_json=metadata_json,
            dedupe_key=dedupe_key,
        )

    async def _employee_user_id(
        self, *, organization_id: str, employee_id: str | None
    ) -> str | None:
        if employee_id is None:
            return None
        employee = await self.session.get(Employee, employee_id)
        if employee is None or employee.organization_id != organization_id:
            return None
        return employee.user_id

    async def _user_name(self, user_id: str | None) -> str | None:
        if not user_id:
            return None
        user = await self.session.get(User, user_id)
        if user is None:
            return None
        return user.full_name or user.email

    async def notify_work_item_created(
        self, *, organization_id: str, work_item: Any, source_label: str
    ) -> None:
        assignee_user_id = await self._employee_user_id(
            organization_id=organization_id,
            employee_id=work_item.assigned_employee_id,
        )
        entity_type = "inbox_item"
        entity_id = f"work_item:{work_item.id}"
        if assignee_user_id is not None:
            await self.notify_users(
                organization_id=organization_id,
                recipient_user_ids=[assignee_user_id],
                notification_type="inbox_work_assigned",
                title=f"New work assigned: {work_item.title}",
                body=f"{source_label} work was assigned to you.",
                entity_type=entity_type,
                entity_id=entity_id,
                metadata_json={"work_item_id": work_item.id, "source": work_item.source},
                dedupe_key=f"work-item-created:{work_item.id}",
            )
            return
        if work_item.priority in {WorkItemPriority.HIGH, WorkItemPriority.URGENT}:
            await self.notify_permission(
                organization_id=organization_id,
                permission=WORK_WRITE,
                notification_type="inbox_high_priority_work",
                title=f"{work_item.priority.value.title()} work needs triage: {work_item.title}",
                body=f"{source_label} work has no owner yet.",
                entity_type=entity_type,
                entity_id=entity_id,
                metadata_json={"work_item_id": work_item.id, "source": work_item.source},
                dedupe_key=f"work-item-created:{work_item.id}",
            )

    async def notify_assignment(
        self,
        *,
        organization_id: str,
        item_type: str,
        item_id: str,
        title: str,
        assigned_employee_id: str | None,
        actor_user_id: str,
    ) -> None:
        recipient = await self._employee_user_id(
            organization_id=organization_id, employee_id=assigned_employee_id
        )
        if recipient is None or recipient == actor_user_id:
            return
        actor_name = await self._user_name(actor_user_id)
        await self.notify_users(
            organization_id=organization_id,
            recipient_user_ids=[recipient],
            notification_type="inbox_work_assigned",
            title=f"Work assigned: {title}",
            body=f"{actor_name or 'A teammate'} assigned this item to you.",
            entity_type="inbox_item",
            entity_id=f"{item_type}:{item_id}",
            metadata_json={"item_type": item_type, "item_id": item_id},
        )

    async def notify_approval_requested(
        self,
        *,
        organization_id: str,
        approval: Any,
        task_title: str,
        requested_by_user_id: str,
    ) -> None:
        await self.notify_permission(
            organization_id=organization_id,
            permission=APPROVAL_DECIDE,
            notification_type="inbox_approval_requested",
            title=f"Approval required: {approval.proposed_action}",
            body=approval.change_summary or f"Approval requested for {task_title}.",
            entity_type="inbox_item",
            entity_id=f"task:{approval.task_id}",
            metadata_json={
                "approval_id": approval.id,
                "task_id": approval.task_id,
                "proposed_action": approval.proposed_action,
            },
            dedupe_key=f"approval-requested:{approval.id}",
            exclude_user_ids={requested_by_user_id},
        )

    async def notify_approval_decision(
        self, *, organization_id: str, approval: Any, task_title: str
    ) -> None:
        await self.notify_users(
            organization_id=organization_id,
            recipient_user_ids=[approval.requested_by_user_id],
            notification_type=f"inbox_approval_{approval.status.value}",
            title=f"Approval {approval.status.value}: {approval.proposed_action}",
            body=approval.decision_note or f"Decision recorded for {task_title}.",
            entity_type="inbox_item",
            entity_id=f"task:{approval.task_id}",
            metadata_json={"approval_id": approval.id, "task_id": approval.task_id},
            dedupe_key=f"approval-decision:{approval.id}",
        )

    async def notify_ai_result(
        self,
        *,
        organization_id: str,
        execution: Any,
        task_title: str,
        task_assigned_employee_id: str | None,
        task_created_by_user_id: str | None,
    ) -> None:
        recipient = await self._employee_user_id(
            organization_id=organization_id, employee_id=task_assigned_employee_id
        )
        recipients = [recipient or task_created_by_user_id or ""]
        succeeded = execution.status.value == "succeeded"
        await self.notify_users(
            organization_id=organization_id,
            recipient_user_ids=recipients,
            notification_type="inbox_ai_succeeded" if succeeded else "inbox_ai_failed",
            title=(
                f"AI completed: {task_title}" if succeeded else f"AI execution failed: {task_title}"
            ),
            body=(
                execution.output_summary
                or execution.error_message
                or "Open the inbox to review the result."
            ),
            entity_type="inbox_item",
            entity_id=f"task:{execution.task_id}",
            metadata_json={
                "execution_id": execution.id,
                "task_id": execution.task_id,
                "status": execution.status.value,
            },
            dedupe_key=f"ai-result:{execution.id}",
        )

    async def notify_overdue(
        self,
        *,
        organization_id: str,
        item_type: str,
        item_id: str,
        title: str,
        due_at: datetime,
        assigned_employee_id: str | None,
        created_by_user_id: str | None,
    ) -> None:
        recipient = await self._employee_user_id(
            organization_id=organization_id, employee_id=assigned_employee_id
        )
        recipients = [recipient or created_by_user_id or ""]
        day = due_at.date().isoformat()
        await self.notify_users(
            organization_id=organization_id,
            recipient_user_ids=recipients,
            notification_type="inbox_overdue",
            title=f"Overdue: {title}",
            body=f"This item was due on {day} and is still open.",
            entity_type="inbox_item",
            entity_id=f"{item_type}:{item_id}",
            metadata_json={"item_type": item_type, "item_id": item_id, "due_at": day},
            dedupe_key=f"overdue:{item_type}:{item_id}:{day}",
        )
