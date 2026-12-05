"""Durable email outbox persistence."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.email import EmailDeliveryLog, EmailOutbox
from app.models.enums import EmailOutboxStatus
from app.repositories.base import utcnow


class EmailOutboxRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, outbox_id: str) -> EmailOutbox | None:
        stmt = select(EmailOutbox).where(EmailOutbox.id == outbox_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_idempotency(self, key: str) -> EmailOutbox | None:
        stmt = select(EmailOutbox).where(EmailOutbox.idempotency_key == key)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def add_unique(self, outbox: EmailOutbox) -> tuple[EmailOutbox, bool]:
        """Insert once by idempotency key.

        A nested savepoint keeps a duplicate-key race from poisoning the caller's
        transaction, which also contains the token/business change.
        """
        try:
            async with self.session.begin_nested():
                self.session.add(outbox)
                await self.session.flush()
        except IntegrityError:
            existing = await self.get_by_idempotency(outbox.idempotency_key)
            if existing is None:
                raise
            return existing, False
        await self.session.refresh(outbox)
        return outbox, True

    async def find_recent_for_user(
        self, *, user_id: str, template: str, since: datetime
    ) -> EmailOutbox | None:
        stmt = (
            select(EmailOutbox)
            .where(
                EmailOutbox.user_id == user_id,
                EmailOutbox.template == template,
                EmailOutbox.created_at >= since,
            )
            .order_by(EmailOutbox.created_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def claim_due(self, *, limit: int) -> list[EmailOutbox]:
        now = utcnow()
        stmt = (
            select(EmailOutbox)
            .where(
                EmailOutbox.status == EmailOutboxStatus.PENDING,
                EmailOutbox.next_attempt_at <= now,
            )
            .order_by(EmailOutbox.next_attempt_at, EmailOutbox.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        for row in rows:
            row.status = EmailOutboxStatus.PROCESSING
            row.locked_at = now
            row.attempts += 1
        await self.session.flush()
        return rows

    async def recover_stale(self, *, older_than: datetime) -> int:
        stmt = select(EmailOutbox).where(
            EmailOutbox.status == EmailOutboxStatus.PROCESSING,
            EmailOutbox.locked_at < older_than,
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        for row in rows:
            row.status = EmailOutboxStatus.PENDING
            row.next_attempt_at = utcnow()
            row.last_error = "delivery worker timed out"
        await self.session.flush()
        return len(rows)

    async def add_delivery_log(self, log: EmailDeliveryLog) -> EmailDeliveryLog:
        self.session.add(log)
        await self.session.flush()
        return log

    async def list_for_organization(
        self,
        *,
        organization_id: str,
        status: EmailOutboxStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[EmailOutbox]:
        stmt = select(EmailOutbox).where(EmailOutbox.organization_id == organization_id)
        if status is not None:
            stmt = stmt.where(EmailOutbox.status == status)
        stmt = (
            stmt.order_by(EmailOutbox.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def stats_for_organization(self, *, organization_id: str) -> dict[str, int]:
        stmt = (
            select(EmailOutbox.status, func.count(EmailOutbox.id))
            .where(EmailOutbox.organization_id == organization_id)
            .group_by(EmailOutbox.status)
        )
        rows = (await self.session.execute(stmt)).all()
        stats = {status.value: 0 for status in EmailOutboxStatus}
        stats.update({str(status.value): int(count) for status, count in rows})
        stats["total"] = sum(count for _, count in rows)
        return stats

    async def retry(self, row: EmailOutbox) -> EmailOutbox:
        row.status = EmailOutboxStatus.PENDING
        row.attempts = 0
        row.next_attempt_at = utcnow()
        row.locked_at = None
        row.failed_at = None
        row.last_error = None
        await self.session.flush()
        return row
