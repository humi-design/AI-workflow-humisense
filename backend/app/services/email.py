"""Transactional email outbox service and delivery worker."""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.email.provider import (
    EmailProvider,
    OutgoingEmail,
    SMTPEmailProvider,
    build_email_provider,
)
from app.email.templates import render_email
from app.models.email import EmailDeliveryLog, EmailOutbox
from app.models.enums import EmailDeliveryStatus, EmailOutboxStatus
from app.models.membership import OrganizationInvitation
from app.models.organization import Organization
from app.models.user import User
from app.repositories.base import utcnow
from app.repositories.email import EmailOutboxRepository
from app.security.encryption import SensitiveDataCipher

logger = logging.getLogger(__name__)


def _brand_context(organization: Organization | None) -> dict[str, str]:
    if organization is None:
        return {}
    return {
        key: value
        for key, value in {
            "name": organization.brand_name or organization.name,
            "primary_color": organization.brand_primary_color or "",
            "logo_url": organization.brand_logo_url or "",
        }.items()
        if value
    }


@dataclass(frozen=True, slots=True)
class EmailDispatchResult:
    claimed: int
    sent: int
    failed: int


class EmailService:
    """Create durable email jobs in the caller's transaction."""

    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.repo = EmailOutboxRepository(session)
        self.cipher = SensitiveDataCipher.from_settings(settings, domain="email-outbox")

    async def enqueue(
        self,
        *,
        template: str,
        recipient_email: str,
        context: dict[str, Any],
        idempotency_key: str,
        organization_id: str | None = None,
        user_id: str | None = None,
    ) -> EmailOutbox:
        organization = (
            await self.session.get(Organization, organization_id)
            if organization_id
            else None
        )
        rendered = render_email(
            template,
            {key: str(value) for key, value in context.items() if value is not None},
            self.settings,
            brand=_brand_context(organization),
        )
        outbox = EmailOutbox(
            organization_id=organization_id,
            user_id=user_id,
            recipient_email=recipient_email.lower().strip(),
            template=template,
            subject=rendered.subject,
            context_encrypted=self.cipher.encrypt(json.dumps(context, separators=(",", ":"))),
            idempotency_key=idempotency_key[:255],
            max_attempts=self.settings.email_outbox_max_attempts,
            next_attempt_at=utcnow(),
        )
        record, _created = await self.repo.add_unique(outbox)
        return record

    async def _enqueue_deduped(
        self,
        *,
        template: str,
        recipient_email: str,
        context: dict[str, Any],
        user_id: str,
        organization_id: str | None,
    ) -> EmailOutbox:
        window = self.settings.email_dedup_window_minutes
        if window <= 0:
            key = f"{template}:{user_id}:{uuid.uuid4().hex}"
        else:
            bucket = int(utcnow().timestamp() // (window * 60))
            key = f"{template}:{user_id}:{bucket}"
            existing = await self.repo.get_by_idempotency(key)
            if existing is not None and existing.status != EmailOutboxStatus.FAILED:
                return existing
            if existing is not None:
                key = f"{key}:{uuid.uuid4().hex}"
        return await self.enqueue(
            template=template,
            recipient_email=recipient_email,
            context=context,
            idempotency_key=key,
            organization_id=organization_id,
            user_id=user_id,
        )

    async def queue_email_verification(
        self, *, user: User, token: str, organization_id: str, organization_name: str
    ) -> EmailOutbox:
        return await self._enqueue_deduped(
            template="verify_email",
            recipient_email=user.email,
            user_id=user.id,
            organization_id=organization_id,
            context={
                "token": token,
                "full_name": user.full_name,
                "organization_name": organization_name,
            },
        )

    async def queue_password_reset(
        self, *, user: User, token: str, organization_name: str
    ) -> EmailOutbox:
        return await self._enqueue_deduped(
            template="password_reset",
            recipient_email=user.email,
            user_id=user.id,
            organization_id=user.organization_id,
            context={
                "token": token,
                "full_name": user.full_name,
                "organization_name": organization_name,
            },
        )

    async def queue_invitation(
        self,
        *,
        invitation: OrganizationInvitation,
        token: str,
        organization_name: str,
        inviter_name: str | None = None,
    ) -> EmailOutbox:
        return await self.enqueue(
            template="invitation",
            recipient_email=invitation.email,
            organization_id=invitation.organization_id,
            context={
                "token": token,
                "organization_name": organization_name,
                "inviter_name": inviter_name,
            },
            idempotency_key=f"invitation:{invitation.id}",
        )

    async def queue_invitation_accepted(
        self,
        *,
        inviter: User | None,
        invitee: User,
        organization_id: str,
        organization_name: str,
    ) -> EmailOutbox | None:
        if inviter is None:
            return None
        return await self.enqueue(
            template="invitation_accepted",
            recipient_email=inviter.email,
            organization_id=organization_id,
            user_id=inviter.id,
            context={
                "full_name": invitee.full_name or invitee.email,
                "organization_name": organization_name,
            },
            idempotency_key=f"invitation-accepted:{invitee.id}:{organization_id}",
        )

    async def queue_security_notification(
        self, *, user: User, organization_id: str | None, organization_name: str, event_type: str
    ) -> EmailOutbox:
        return await self.enqueue(
            template="security_alert",
            recipient_email=user.email,
            organization_id=organization_id,
            user_id=user.id,
            context={
                "event_type": event_type,
                "organization_name": organization_name,
            },
            idempotency_key=f"security-alert:{user.id}:{event_type}:{uuid.uuid4().hex}",
        )

    async def queue_mfa_notification(
        self, *, user: User, organization_id: str, organization_name: str, enabled: bool
    ) -> EmailOutbox:
        return await self.enqueue(
            template="mfa_enabled" if enabled else "mfa_disabled",
            recipient_email=user.email,
            organization_id=organization_id,
            user_id=user.id,
            context={"full_name": user.full_name, "organization_name": organization_name},
            idempotency_key=(
                f"mfa:{'enabled' if enabled else 'disabled'}:{user.id}:{uuid.uuid4().hex}"
            ),
        )

    async def recent_for_user(
        self, *, template: str, user_id: str
    ) -> EmailOutbox | None:
        if self.settings.email_dedup_window_minutes <= 0:
            return None
        return await self.repo.find_recent_for_user(
            user_id=user_id,
            template=template,
            since=utcnow() - timedelta(minutes=self.settings.email_dedup_window_minutes),
        )

    async def get_status(self, outbox_id: str) -> EmailOutbox | None:
        return await self.repo.get(outbox_id)

    async def list_for_organization(
        self,
        *,
        organization_id: str,
        status: EmailOutboxStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[EmailOutbox]:
        return await self.repo.list_for_organization(
            organization_id=organization_id,
            status=status,
            limit=limit,
            offset=offset,
        )

    async def stats_for_organization(self, *, organization_id: str) -> dict[str, int]:
        return await self.repo.stats_for_organization(organization_id=organization_id)

    async def retry_for_organization(
        self, *, organization_id: str, outbox_id: str
    ) -> EmailOutbox | None:
        row = await self.repo.get(outbox_id)
        if row is None or row.organization_id != organization_id:
            return None
        return await self.repo.retry(row)


class EmailDispatcher:
    """Claim and deliver due outbox rows with bounded exponential retry."""

    def __init__(
        self,
        *,
        database,
        settings: Settings,
        provider: EmailProvider | None = None,
    ) -> None:
        self.database = database
        self.settings = settings
        self._explicit_provider = provider
        self.default_provider = provider or build_email_provider(settings)
        self.cipher = SensitiveDataCipher.from_settings(settings, domain="email-outbox")
        self.smtp_cipher = SensitiveDataCipher.from_settings(
            settings, domain="organization-smtp"
        )

    def _provider_for(self, organization: Organization | None) -> EmailProvider:
        if self._explicit_provider is not None:
            return self._explicit_provider
        if (
            organization is not None
            and organization.smtp_enabled
            and organization.smtp_host
            and organization.smtp_password_encrypted
        ):
            password = self.smtp_cipher.decrypt(organization.smtp_password_encrypted)
            tenant_settings = self.settings.model_copy(
                update={
                    "email_transport": "smtp",
                    "smtp_host": organization.smtp_host,
                    "smtp_port": organization.smtp_port,
                    "smtp_username": organization.smtp_username,
                    "smtp_password": SecretStr(password),
                    "smtp_use_tls": organization.smtp_use_tls,
                    "smtp_use_ssl": organization.smtp_use_ssl,
                    "email_from_address": (
                        organization.email_from_address
                        or self.settings.email_from_address
                    ),
                    "email_from_name": (
                        organization.email_from_name
                        or organization.brand_name
                        or self.settings.email_from_name
                    ),
                }
            )
            return SMTPEmailProvider(tenant_settings)
        return self.default_provider

    async def process_due(self, *, limit: int | None = None) -> EmailDispatchResult:
        limit = limit or self.settings.email_outbox_batch_size
        async with self.database.session_factory()() as session:
            repo = EmailOutboxRepository(session)
            await repo.recover_stale(
                older_than=utcnow() - timedelta(minutes=10)
            )
            rows = await repo.claim_due(limit=limit)
            await session.commit()
            row_ids = [row.id for row in rows]

        sent = failed = 0
        for outbox_id in row_ids:
            if await self._deliver(outbox_id):
                sent += 1
            else:
                failed += 1
        return EmailDispatchResult(claimed=len(row_ids), sent=sent, failed=failed)

    async def _deliver(self, outbox_id: str) -> bool:
        async with self.database.session_factory()() as session:
            repo = EmailOutboxRepository(session)
            row = await repo.get(outbox_id)
            if row is None:
                return False
            if row.status != EmailOutboxStatus.PROCESSING:
                return False
            provider = self.default_provider
            try:
                if not row.context_encrypted:
                    raise ValueError("Email context is no longer available.")
                organization = (
                    await session.get(Organization, row.organization_id)
                    if row.organization_id
                    else None
                )
                provider = self._provider_for(organization)
                context = json.loads(self.cipher.decrypt(row.context_encrypted))
                rendered = render_email(
                    row.template,
                    context,
                    self.settings,
                    brand=_brand_context(organization),
                )
                message_id = await provider.send(
                    OutgoingEmail(
                        recipient=row.recipient_email,
                        subject=rendered.subject,
                        text=rendered.text,
                        html=rendered.html,
                        template=row.template,
                        message_id=f"<{row.id}@humisense.local>",
                    )
                )
            except Exception as exc:
                row.last_error = str(exc)[:2000]
                if row.attempts >= row.max_attempts:
                    row.status = EmailOutboxStatus.FAILED
                    row.failed_at = utcnow()
                else:
                    row.status = EmailOutboxStatus.PENDING
                    delay = min(
                        self.settings.email_outbox_retry_base_seconds
                        * (2 ** max(0, row.attempts - 1)),
                        self.settings.email_outbox_retry_max_seconds,
                    )
                    row.next_attempt_at = utcnow() + timedelta(seconds=delay)
                await repo.add_delivery_log(
                    EmailDeliveryLog(
                        outbox_id=row.id,
                        attempt=row.attempts,
                        status=EmailDeliveryStatus.FAILED,
                        provider=provider.name,
                        error=row.last_error,
                    )
                )
                await session.commit()
                logger.warning(
                    "email_delivery_failed",
                    extra={"event": "email_delivery_failed", "template": row.template},
                )
                return False
            row.status = EmailOutboxStatus.SENT
            row.sent_at = utcnow()
            row.last_error = None
            row.provider_message_id = message_id
            row.context_encrypted = ""
            await repo.add_delivery_log(
                EmailDeliveryLog(
                    outbox_id=row.id,
                    attempt=row.attempts,
                    status=EmailDeliveryStatus.SENT,
                    provider=provider.name,
                    provider_message_id=message_id,
                )
            )
            await session.commit()
            return True
