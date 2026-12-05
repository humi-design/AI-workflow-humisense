"""Abuse protection and security-event alerting."""

from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import RateLimitedError
from app.models.organization import Organization
from app.models.security import SecurityEvent
from app.repositories.base import utcnow
from app.repositories.membership import MembershipRepository
from app.repositories.security import RateLimitRepository, SecurityEventRepository
from app.services.email import EmailService
from app.services.operations import NotificationService

logger = logging.getLogger(__name__)


def _key_hash(value: str) -> str:
    return hashlib.sha256(f"humisense:rate-limit:{value}".encode()).hexdigest()


class RateLimiter:
    """Database-backed limiter suitable for a single cPanel deployment.

    Redis can implement the same ``enforce`` contract later without changing
    callers. The table is deliberately small and indexed by action/key/window.
    """

    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.repo = RateLimitRepository(session)

    async def enforce(
        self,
        *,
        action: str,
        key: str,
        limit: int,
        window_minutes: int,
        lockout_minutes: int = 0,
    ) -> None:
        if not self.settings.auth_rate_limit_enabled:
            return
        now = utcnow()
        key_hash = _key_hash(f"{action}:{key}")
        blocked = await self.repo.get_active_block(
            action=action, key_hash=key_hash, now=now
        )
        if blocked is not None:
            raise RateLimitedError(max(1, int((blocked - now).total_seconds())))
        window_start = datetime.fromtimestamp(
            int(now.timestamp() // (window_minutes * 60)) * (window_minutes * 60),
            tz=UTC,
        ).replace(tzinfo=None)
        blocked_until = (
            now + timedelta(minutes=lockout_minutes) if lockout_minutes > 0 else None
        )
        count, current_block = await self.repo.consume(
            action=action,
            key_hash=key_hash,
            window_start=window_start,
            limit=limit,
            blocked_until=blocked_until,
        )
        # Persist the counter even when the authentication attempt later fails.
        await self.session.commit()
        if current_block is not None and current_block > now:
            raise RateLimitedError(max(1, int((current_block - now).total_seconds())))
        if count > limit:
            retry_after = int(
                (window_start + timedelta(minutes=window_minutes) - now).total_seconds()
            )
            raise RateLimitedError(max(1, retry_after))

    async def reset(self, *, action: str, key: str) -> None:
        await self.repo.clear(action=action, key_hash=_key_hash(f"{action}:{key}"))
        await self.session.commit()


class SecurityEventService:
    """Record security events and alert the right administrators once."""

    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.repo = SecurityEventRepository(session)
        self.memberships = MembershipRepository(session)
        self.notifications = NotificationService(session)
        self.email = EmailService(session, settings=settings)

    async def record(
        self,
        *,
        event_type: str,
        organization_id: str | None,
        user_id: str | None = None,
        severity: str = "info",
        ip_address: str | None = None,
        user_agent: str | None = None,
        metadata: dict[str, Any] | None = None,
        dedupe_key: str | None = None,
    ) -> SecurityEvent:
        bucket = int(utcnow().timestamp() // 300)
        key = dedupe_key or f"{event_type}:{organization_id}:{user_id}:{bucket}"
        event = SecurityEvent(
            organization_id=organization_id,
            user_id=user_id,
            event_type=event_type,
            severity=severity,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata_json=metadata or {},
            dedupe_key=key[:255],
        )
        record, created = await self.repo.add_unique(event)
        if not created:
            return record
        await self._alert(record)
        return record

    async def _alert(self, event: SecurityEvent) -> None:
        if event.organization_id is None:
            return
        organization = await self.session.get(Organization, event.organization_id)
        if organization is None:
            return
        try:
            admins = await self.memberships.list_active_admin_users(
                organization_id=event.organization_id
            )
            for admin in admins:
                await self.notifications.create(
                    organization_id=event.organization_id,
                    recipient_user_id=admin.id,
                    notification_type="security_event",
                    title="Security event recorded",
                    body=(
                        "A security event was recorded. Review the audit and security "
                        "events for details."
                    ),
                    entity_type="security_event",
                    entity_id=event.id,
                    metadata_json={"event_type": event.event_type, "severity": event.severity},
                )
                if self.settings.security_alert_email_enabled:
                    await self.email.queue_security_notification(
                        user=admin,
                        organization_id=event.organization_id,
                        organization_name=organization.name,
                        event_type=event.event_type,
                    )
            event.alerted_at = utcnow()
            await self.session.flush()
        except Exception:
            logger.exception(
                "security_alert_delivery_failed",
                extra={"event": "security_alert_delivery_failed"},
            )
