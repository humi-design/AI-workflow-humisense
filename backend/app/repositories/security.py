"""Persistence for MFA, abuse protection and security events."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.security import (
    MfaRecoveryCode,
    OrganizationLifecycleEvent,
    RateLimitBucket,
    SecurityEvent,
    UserMfa,
    WebAuthnChallenge,
    WebAuthnCredential,
)
from app.repositories.base import utcnow


class UserMfaRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_for_user(self, user_id: str) -> UserMfa | None:
        stmt = select(UserMfa).where(UserMfa.user_id == user_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def save(self, credential: UserMfa) -> UserMfa:
        self.session.add(credential)
        await self.session.flush()
        await self.session.refresh(credential)
        return credential

    async def delete_for_user(self, user_id: str) -> None:
        credential = await self.get_for_user(user_id)
        if credential is not None:
            await self.session.delete(credential)
            await self.session.flush()


class RecoveryCodeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def replace_for_user(self, *, user_id: str, code_hashes: list[str]) -> None:
        existing = await self.list_for_user(user_id=user_id)
        for code in existing:
            await self.session.delete(code)
        for code_hash in code_hashes:
            self.session.add(MfaRecoveryCode(user_id=user_id, code_hash=code_hash))
        await self.session.flush()

    async def list_for_user(self, *, user_id: str) -> list[MfaRecoveryCode]:
        stmt = select(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user_id)
        return list((await self.session.execute(stmt)).scalars().all())

    async def use_code(self, *, user_id: str, code_hash: str) -> bool:
        stmt = (
            select(MfaRecoveryCode)
            .where(
                MfaRecoveryCode.user_id == user_id,
                MfaRecoveryCode.code_hash == code_hash,
                MfaRecoveryCode.used_at.is_(None),
            )
            .with_for_update()
        )
        code = (await self.session.execute(stmt)).scalar_one_or_none()
        if code is None:
            return False
        code.used_at = utcnow()
        await self.session.flush()
        return True


class RateLimitRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def clear(self, *, action: str, key_hash: str) -> int:
        result = await self.session.execute(
            delete(RateLimitBucket).where(
                RateLimitBucket.action == action,
                RateLimitBucket.key_hash == key_hash,
            )
        )
        return int(result.rowcount or 0)

    async def get_active_block(
        self, *, action: str, key_hash: str, now: datetime
    ) -> datetime | None:
        stmt = (
            select(RateLimitBucket.blocked_until)
            .where(
                RateLimitBucket.action == action,
                RateLimitBucket.key_hash == key_hash,
                RateLimitBucket.blocked_until > now,
            )
            .order_by(RateLimitBucket.blocked_until.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def consume(
        self,
        *,
        action: str,
        key_hash: str,
        window_start: datetime,
        limit: int,
        blocked_until: datetime | None,
    ) -> tuple[int, datetime | None]:
        stmt = (
            select(RateLimitBucket)
            .where(
                RateLimitBucket.action == action,
                RateLimitBucket.key_hash == key_hash,
                RateLimitBucket.window_start == window_start,
            )
            .with_for_update()
        )
        bucket = (await self.session.execute(stmt)).scalar_one_or_none()
        if bucket is None:
            bucket = RateLimitBucket(
                action=action,
                key_hash=key_hash,
                window_start=window_start,
                count=1,
                blocked_until=blocked_until if limit <= 1 else None,
            )
            self.session.add(bucket)
            try:
                await self.session.flush()
            except IntegrityError:
                await self.session.rollback()
                return await self.consume(
                    action=action,
                    key_hash=key_hash,
                    window_start=window_start,
                    limit=limit,
                    blocked_until=blocked_until,
                )
        else:
            bucket.count += 1
            if bucket.count >= limit and blocked_until is not None:
                bucket.blocked_until = blocked_until
            await self.session.flush()
        return bucket.count, bucket.blocked_until


class SecurityEventRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_unique(self, event: SecurityEvent) -> tuple[SecurityEvent, bool]:
        try:
            async with self.session.begin_nested():
                self.session.add(event)
                await self.session.flush()
        except IntegrityError:
            stmt = select(SecurityEvent).where(SecurityEvent.dedupe_key == event.dedupe_key)
            existing = (await self.session.execute(stmt)).scalar_one_or_none()
            if existing is None:
                raise
            return existing, False
        await self.session.refresh(event)
        return event, True

    async def list_recent(
        self, *, organization_id: str | None, limit: int = 100
    ) -> list[SecurityEvent]:
        stmt = select(SecurityEvent).order_by(SecurityEvent.created_at.desc()).limit(limit)
        if organization_id is not None:
            stmt = stmt.where(SecurityEvent.organization_id == organization_id)
        return list((await self.session.execute(stmt)).scalars().all())


class OrganizationLifecycleRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, event: OrganizationLifecycleEvent) -> OrganizationLifecycleEvent:
        self.session.add(event)
        await self.session.flush()
        await self.session.refresh(event)
        return event

    async def list_for_org(self, *, organization_id: str) -> list[OrganizationLifecycleEvent]:
        stmt = (
            select(OrganizationLifecycleEvent)
            .where(OrganizationLifecycleEvent.organization_id == organization_id)
            .order_by(OrganizationLifecycleEvent.created_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())


class WebAuthnCredentialRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_for_user(self, user_id: str) -> list[WebAuthnCredential]:
        stmt = (
            select(WebAuthnCredential)
            .where(WebAuthnCredential.user_id == user_id)
            .order_by(WebAuthnCredential.created_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_for_user(
        self, *, user_id: str, credential_id: str
    ) -> WebAuthnCredential | None:
        stmt = select(WebAuthnCredential).where(
            WebAuthnCredential.user_id == user_id,
            WebAuthnCredential.credential_id == credential_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_id(self, credential_id: str) -> WebAuthnCredential | None:
        return await self.session.get(WebAuthnCredential, credential_id)

    async def add(self, credential: WebAuthnCredential) -> WebAuthnCredential:
        self.session.add(credential)
        await self.session.flush()
        return credential

    async def delete(self, credential: WebAuthnCredential) -> None:
        await self.session.delete(credential)
        await self.session.flush()


class WebAuthnChallengeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, challenge: WebAuthnChallenge) -> WebAuthnChallenge:
        self.session.add(challenge)
        await self.session.flush()
        return challenge

    async def get_for_update(self, challenge_id: str) -> WebAuthnChallenge | None:
        stmt = (
            select(WebAuthnChallenge)
            .where(WebAuthnChallenge.id == challenge_id)
            .with_for_update()
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()
