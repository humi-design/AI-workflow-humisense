"""Humisense Mini summary and actionable notification aggregation."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import ConnectorStatus, ConnectorType, NotificationStatus, WorkItemPriority
from app.models.operations import Notification
from app.repositories.base import utcnow
from app.repositories.integration import ConnectorRepository
from app.schemas.inbox import (
    InboxCategory,
    InboxItemRead,
    InboxSort,
    InboxSortDirection,
)
from app.schemas.mini import (
    MiniNotificationKind,
    MiniNotificationRead,
    MiniNotificationsRead,
    MiniSourceKey,
    MiniSourceRead,
    MiniSummaryRead,
)
from app.services.inbox import InboxService
from app.services.operations import NotificationService

_INDUSTRIAL_SOURCES = {"canary", "industrial_alert", "ml", "mqtt", "opcua"}
_SOURCE_MEMBERS: dict[MiniSourceKey, set[str]] = {
    MiniSourceKey.EMAIL: {"email"},
    MiniSourceKey.TEAMS: {"teams"},
    MiniSourceKey.SLACK: {"slack"},
    MiniSourceKey.WHATSAPP: {"whatsapp_business"},
    MiniSourceKey.PRODUCTION: _INDUSTRIAL_SOURCES,
    MiniSourceKey.AI_WORKFORCE: {"ai_task", "ai_workforce", "workforce", "copilot"},
}
_SOURCE_CONNECTORS: dict[MiniSourceKey, set[ConnectorType]] = {
    MiniSourceKey.EMAIL: {ConnectorType.EMAIL},
    MiniSourceKey.TEAMS: {ConnectorType.TEAMS},
    MiniSourceKey.SLACK: {ConnectorType.SLACK},
    MiniSourceKey.WHATSAPP: {ConnectorType.WHATSAPP_BUSINESS},
    MiniSourceKey.PRODUCTION: {
        ConnectorType.CANARY,
        ConnectorType.MQTT,
        ConnectorType.OPCUA,
    },
    MiniSourceKey.AI_WORKFORCE: set(),
}
_SOURCE_LABELS = {
    MiniSourceKey.ALL: "All",
    MiniSourceKey.EMAIL: "Email",
    MiniSourceKey.TEAMS: "Teams",
    MiniSourceKey.SLACK: "Slack",
    MiniSourceKey.WHATSAPP: "WhatsApp",
    MiniSourceKey.PRODUCTION: "Production",
    MiniSourceKey.AI_WORKFORCE: "AI Workforce",
}
_SOURCE_ORDER = [
    MiniSourceKey.ALL,
    MiniSourceKey.EMAIL,
    MiniSourceKey.TEAMS,
    MiniSourceKey.SLACK,
    MiniSourceKey.WHATSAPP,
    MiniSourceKey.PRODUCTION,
    MiniSourceKey.AI_WORKFORCE,
]


class MiniService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.inbox = InboxService(session)
        self.notifications = NotificationService(session)
        self.connectors = ConnectorRepository(session)

    async def summary(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> MiniSummaryRead:
        poll = await self.inbox.poll(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
        )
        unread = await self.notifications.list_for_user(
            organization_id=organization_id,
            recipient_user_id=user_id,
            status=NotificationStatus.UNREAD,
            limit=100,
        )
        connectors = await self.connectors.list(organization_id=organization_id, limit=100)
        active_types = {
            connector.connector_type
            for connector in connectors
            if connector.status == ConnectorStatus.ACTIVE and connector.is_active
        }
        production_count = sum(poll.source_counts.get(source, 0) for source in _INDUSTRIAL_SOURCES)
        resolved_count = sum(
            poll.status_counts.get(status, 0) for status in {"completed", "resolved", "dismissed"}
        )
        closed_other = sum(
            poll.status_counts.get(status, 0) for status in {"failed", "cancelled", "rejected"}
        )
        open_count = max(poll.counts.get("all", 0) - resolved_count - closed_other, 0)
        unread_count = len(unread)
        badge = poll.counts.get(InboxCategory.NEEDS_ATTENTION.value, 0) + unread_count
        sources = [
            self._source_read(
                key=key,
                source_counts=poll.source_counts,
                active_connector_types=active_types,
                total=poll.counts.get("all", 0),
            )
            for key in _SOURCE_ORDER
        ]
        return MiniSummaryRead(
            open_count=open_count,
            resolved_count=resolved_count,
            needs_attention_count=poll.counts.get(InboxCategory.NEEDS_ATTENTION.value, 0),
            awaiting_approval_count=poll.counts.get(InboxCategory.AWAITING_APPROVAL.value, 0),
            production_alert_count=production_count,
            unread_notification_count=unread_count,
            notification_badge=badge,
            current_employee_id=poll.current_employee_id,
            last_updated_at=poll.latest_updated_at,
            generated_at=poll.generated_at,
            revision=poll.revision,
            sources=sources,
        )

    async def notification_feed(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        limit: int = 20,
    ) -> MiniNotificationsRead:
        page = await self.inbox.list_items(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            sort=InboxSort.UPDATED,
            direction=InboxSortDirection.DESC,
            limit=max(limit * 3, 50),
        )
        entries: dict[str, MiniNotificationRead] = {}
        for item in page.items:
            entry = self._item_notification(item)
            if entry is not None:
                entries[entry.id] = entry
        stored = await self.notifications.list_for_user(
            organization_id=organization_id,
            recipient_user_id=user_id,
            limit=max(limit * 2, 40),
        )
        for notification in stored:
            entry = self._stored_notification(notification)
            entries.setdefault(entry.id, entry)
        ordered = sorted(entries.values(), key=lambda entry: entry.created_at, reverse=True)[:limit]
        return MiniNotificationsRead(
            items=ordered,
            unread_count=sum(1 for entry in ordered if entry.unread),
            generated_at=utcnow(),
        )

    def _source_read(
        self,
        *,
        key: MiniSourceKey,
        source_counts: dict[str, int],
        active_connector_types: set[ConnectorType],
        total: int,
    ) -> MiniSourceRead:
        if key is MiniSourceKey.ALL:
            count = total
            available = True
        else:
            count = sum(source_counts.get(source, 0) for source in _SOURCE_MEMBERS[key])
            available = count > 0 or bool(
                active_connector_types.intersection(_SOURCE_CONNECTORS[key])
            )
        return MiniSourceRead(
            key=key,
            label=_SOURCE_LABELS[key],
            available=available,
            count=count,
        )

    def _item_notification(self, item: InboxItemRead) -> MiniNotificationRead | None:
        failed = item.latest_ai_execution_status == "failed" or item.status == "failed"
        if InboxCategory.COMPLETED in item.categories and not failed:
            return None
        href = f"/inbox?item={item.item_type.value}:{item.item_id}"
        if item.approval_status == "pending" or item.status == "awaiting_approval":
            return MiniNotificationRead(
                id=f"inbox:{item.id}:approval",
                kind=MiniNotificationKind.APPROVAL,
                title=f"Approval needed: {item.title}",
                detail=item.context,
                href=href,
                unread=True,
                created_at=item.updated_at,
                entity_type=item.item_type.value,
                entity_id=item.item_id,
            )
        if failed:
            return MiniNotificationRead(
                id=f"inbox:{item.id}:failed-ai",
                kind=MiniNotificationKind.FAILED_AI,
                title=f"AI task failed: {item.title}",
                detail=item.context,
                href=href,
                unread=True,
                created_at=item.updated_at,
                entity_type=item.item_type.value,
                entity_id=item.item_id,
            )
        if item.latest_ai_execution_status == "succeeded":
            return MiniNotificationRead(
                id=f"inbox:{item.id}:ai-result",
                kind=MiniNotificationKind.AI_RESULT,
                title=f"AI finished: {item.title}",
                detail=item.context,
                href=href,
                unread=False,
                created_at=item.updated_at,
                entity_type=item.item_type.value,
                entity_id=item.item_id,
            )
        if item.source in _INDUSTRIAL_SOURCES or InboxCategory.INDUSTRIAL_ALERTS in item.categories:
            return MiniNotificationRead(
                id=f"inbox:{item.id}:production",
                kind=MiniNotificationKind.PRODUCTION_ALERT,
                title=item.title,
                detail=item.context,
                href=href,
                unread=True,
                created_at=item.updated_at,
                entity_type=item.item_type.value,
                entity_id=item.item_id,
            )
        if item.priority in {WorkItemPriority.URGENT, WorkItemPriority.HIGH} or (
            InboxCategory.NEEDS_ATTENTION in item.categories
        ):
            return MiniNotificationRead(
                id=f"inbox:{item.id}:new",
                kind=MiniNotificationKind.NEW_WORK,
                title=item.title,
                detail=item.context,
                href=href,
                unread=True,
                created_at=item.updated_at,
                entity_type=item.item_type.value,
                entity_id=item.item_id,
            )
        return None

    def _stored_notification(self, notification: Notification) -> MiniNotificationRead:
        kind = self._notification_kind(notification.notification_type)
        href = "/"
        if notification.entity_type == "inbox_item" and notification.entity_id:
            href = f"/inbox?item={notification.entity_id}"
        elif notification.entity_type == "approval":
            href = "/inbox"
        return MiniNotificationRead(
            id=f"notification:{notification.id}",
            kind=kind,
            title=notification.title,
            detail=notification.body,
            href=href,
            unread=notification.status == NotificationStatus.UNREAD,
            created_at=notification.created_at,
            entity_type=notification.entity_type,
            entity_id=notification.entity_id,
            notification_id=notification.id,
        )

    @staticmethod
    def _notification_kind(notification_type: str) -> MiniNotificationKind:
        value = notification_type.lower()
        if "approval" in value:
            return MiniNotificationKind.APPROVAL
        if "alert" in value or "production" in value:
            return MiniNotificationKind.PRODUCTION_ALERT
        if "failed" in value or "error" in value:
            return MiniNotificationKind.FAILED_AI
        if "ai" in value or "execution" in value or "workforce" in value:
            return MiniNotificationKind.AI_RESULT
        return MiniNotificationKind.NEW_WORK
