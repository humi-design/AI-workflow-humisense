"""Session and one-time token repositories."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import (
    AuthSession,
    EmailVerificationToken,
    PasswordResetToken,
    RevokedAccessToken,
)
from app.models.enums import AuthSessionStatus
from app.repositories.base import BaseRepository, utcnow


class AuthSessionRepository(BaseRepository[AuthSession]):
    model = AuthSession

    async def get_by_hash(self, token_hash: str, *, for_update: bool = False) -> AuthSession | None:
        stmt = select(AuthSession).where(AuthSession.refresh_token_hash == token_hash)
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_id(self, session_id: str, *, for_update: bool = False) -> AuthSession | None:
        stmt = select(AuthSession).where(AuthSession.id == session_id)
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_active_for_user(self, user_id: str) -> list[AuthSession]:
        stmt = (
            select(AuthSession)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.status == AuthSessionStatus.ACTIVE,
                AuthSession.expires_at > utcnow(),
            )
            .order_by(AuthSession.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def revoke(self, session: AuthSession, *, reason: str) -> None:
        session.status = AuthSessionStatus.REVOKED
        session.revoked_at = utcnow()
        session.revoked_reason = reason
        await self._session.flush()

    async def revoke_family(self, family_id: str, *, reason: str) -> int:
        result = await self._session.execute(
            update(AuthSession)
            .where(
                AuthSession.family_id == family_id,
                AuthSession.status == AuthSessionStatus.ACTIVE,
            )
            .values(
                status=AuthSessionStatus.REVOKED,
                revoked_at=utcnow(),
                revoked_reason=reason,
            )
        )
        return int(result.rowcount or 0)

    async def revoke_all_for_organization(
        self, organization_id: str, *, reason: str
    ) -> int:
        result = await self._session.execute(
            update(AuthSession)
            .where(
                AuthSession.organization_id == organization_id,
                AuthSession.status == AuthSessionStatus.ACTIVE,
            )
            .values(
                status=AuthSessionStatus.REVOKED,
                revoked_at=utcnow(),
                revoked_reason=reason,
            )
        )
        return int(result.rowcount or 0)

    async def revoke_all_for_user_except(
        self, user_id: str, *, session_id: str, reason: str
    ) -> int:
        result = await self._session.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.status == AuthSessionStatus.ACTIVE,
                AuthSession.id != session_id,
            )
            .values(
                status=AuthSessionStatus.REVOKED,
                revoked_at=utcnow(),
                revoked_reason=reason,
            )
        )
        return int(result.rowcount or 0)

    async def revoke_all_for_user(self, user_id: str, *, reason: str) -> int:
        result = await self._session.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.status == AuthSessionStatus.ACTIVE,
            )
            .values(
                status=AuthSessionStatus.REVOKED,
                revoked_at=utcnow(),
                revoked_reason=reason,
            )
        )
        return int(result.rowcount or 0)

    async def mark_replaced(self, session: AuthSession, replacement_id: str) -> None:
        session.status = AuthSessionStatus.REPLACED
        session.revoked_at = utcnow()
        session.revoked_reason = "rotated"
        session.replaced_by_session_id = replacement_id
        await self._session.flush()

    async def mark_expired(self, session: AuthSession) -> None:
        session.status = AuthSessionStatus.EXPIRED
        session.revoked_at = utcnow()
        session.revoked_reason = "expired"
        await self._session.flush()


class RevokedAccessTokenRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def revoke(
        self,
        *,
        jti: str,
        user_id: str,
        organization_id: str,
        expires_at: datetime,
        session_id: str | None,
        reason: str,
    ) -> None:
        self._session.add(
            RevokedAccessToken(
                jti=jti,
                user_id=user_id,
                organization_id=organization_id,
                expires_at=expires_at,
                session_id=session_id,
                reason=reason,
            )
        )
        await self._session.flush()

    async def is_revoked(self, jti: str) -> bool:
        stmt = select(RevokedAccessToken.jti).where(RevokedAccessToken.jti == jti)
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None

    async def consume_challenge(
        self,
        *,
        jti: str,
        user_id: str,
        organization_id: str,
        expires_at: datetime,
    ) -> bool:
        """Atomically burn a one-time MFA challenge token."""
        try:
            async with self._session.begin_nested():
                self._session.add(
                    RevokedAccessToken(
                        jti=jti,
                        user_id=user_id,
                        organization_id=organization_id,
                        expires_at=expires_at,
                        reason="mfa_challenge_used",
                    )
                )
                await self._session.flush()
        except IntegrityError:
            return False
        return True


class PasswordResetTokenRepository(BaseRepository[PasswordResetToken]):
    model = PasswordResetToken

    async def invalidate_for_user(self, user_id: str) -> int:
        result = await self._session.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user_id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=utcnow())
        )
        return int(result.rowcount or 0)

    async def get_by_hash(
        self, token_hash: str, *, for_update: bool = False
    ) -> PasswordResetToken | None:
        stmt = select(PasswordResetToken).where(
            PasswordResetToken.token_hash == token_hash
        )
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()


class EmailVerificationTokenRepository(BaseRepository[EmailVerificationToken]):
    model = EmailVerificationToken

    async def invalidate_for_user(self, user_id: str) -> int:
        result = await self._session.execute(
            update(EmailVerificationToken)
            .where(
                EmailVerificationToken.user_id == user_id,
                EmailVerificationToken.verified_at.is_(None),
            )
            .values(verified_at=utcnow())
        )
        return int(result.rowcount or 0)

    async def get_by_hash(
        self, token_hash: str, *, for_update: bool = False
    ) -> EmailVerificationToken | None:
        stmt = select(EmailVerificationToken).where(
            EmailVerificationToken.token_hash == token_hash
        )
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()
