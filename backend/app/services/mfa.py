"""TOTP enrollment, verification and recovery."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from app.core.logging import get_request_id
from app.models.enums import MembershipStatus
from app.models.organization import Organization
from app.models.security import UserMfa
from app.models.user import User
from app.repositories.auth import AuthSessionRepository, RevokedAccessTokenRepository
from app.repositories.base import utcnow
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.security import RecoveryCodeRepository, UserMfaRepository
from app.repositories.user import UserRepository
from app.security.encryption import SensitiveDataCipher
from app.security.mfa import (
    generate_recovery_codes,
    generate_totp_secret,
    hash_recovery_code,
    provisioning_uri,
    verify_totp,
)
from app.security.passwords import verify_password
from app.security.tokens import decode_mfa_challenge_token
from app.services.email import EmailService
from app.services.operations import AuditService
from app.services.security import RateLimiter, SecurityEventService


class MfaService:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.users = UserRepository(session)
        self.organizations = OrganizationRepository(session)
        self.memberships = MembershipRepository(session)
        self.mfa = UserMfaRepository(session)
        self.recovery = RecoveryCodeRepository(session)
        self.sessions = AuthSessionRepository(session)
        self.revoked_tokens = RevokedAccessTokenRepository(session)
        self.audit = AuditService(session)
        self.events = SecurityEventService(session, settings=settings)
        self.email = EmailService(session, settings=settings)
        self.cipher = SensitiveDataCipher.from_settings(settings, domain="mfa-secret")
        self.limiter = RateLimiter(session, settings=settings)

    async def status(self, *, user: User) -> dict[str, object]:
        credential = await self.mfa.get_for_user(user.id)
        return {
            "enabled": bool(credential and credential.enabled),
            "pending": bool(credential and not credential.enabled),
            "enabled_at": credential.enabled_at if credential else None,
        }

    async def enroll(
        self, *, user: User, password: str, ip_address: str | None, user_agent: str | None
    ) -> tuple[str, str]:
        if not self.settings.mfa_enabled:
            raise ForbiddenError("Multi-factor authentication is disabled.")
        await self.limiter.enforce(
            action="mfa-enroll",
            key=user.id,
            limit=self.settings.mfa_verify_limit,
            window_minutes=self.settings.mfa_verify_window_minutes,
            lockout_minutes=self.settings.mfa_verify_window_minutes,
        )
        if not verify_password(password, user.hashed_password):
            raise UnauthorizedError("The password is incorrect.")
        credential = await self.mfa.get_for_user(user.id)
        if credential is not None and credential.enabled:
            raise ConflictError("MFA is already enabled for this account.")
        secret = generate_totp_secret()
        if credential is None:
            credential = UserMfa(
                user_id=user.id,
                secret_encrypted=self.cipher.encrypt(secret),
                enabled=False,
            )
        else:
            credential.secret_encrypted = self.cipher.encrypt(secret)
            credential.enabled = False
        await self.mfa.save(credential)
        await self.audit.record(
            organization_id=user.organization_id,
            action="auth.mfa.enrollment_started",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return secret, provisioning_uri(
            secret=secret, account_name=user.email, issuer=self.settings.mfa_issuer
        )

    async def activate(
        self,
        *,
        user: User,
        code: str,
        current_session_id: str | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> list[str]:
        if not self.settings.mfa_enabled:
            raise ForbiddenError("Multi-factor authentication is disabled.")
        await self.limiter.enforce(
            action="mfa-activate",
            key=user.id,
            limit=self.settings.mfa_verify_limit,
            window_minutes=self.settings.mfa_verify_window_minutes,
            lockout_minutes=self.settings.mfa_verify_window_minutes,
        )
        credential = await self.mfa.get_for_user(user.id)
        if credential is None:
            raise BadRequestError("Start MFA enrollment first.")
        if credential.enabled:
            raise ConflictError("MFA is already enabled.")
        secret = self.cipher.decrypt(credential.secret_encrypted)
        if not verify_totp(secret, code):
            await self.events.record(
                event_type="mfa.activation_failed",
                organization_id=user.organization_id,
                user_id=user.id,
                severity="warning",
                ip_address=ip_address,
                user_agent=user_agent,
            )
            await self.session.commit()
            raise BadRequestError("The authentication code is invalid.")
        credential.enabled = True
        credential.enabled_at = utcnow()
        await self.mfa.save(credential)
        if current_session_id:
            await self.sessions.revoke_all_for_user_except(
                user.id, session_id=current_session_id, reason="mfa_enabled"
            )
        raw_codes = generate_recovery_codes(self.settings.mfa_recovery_code_count)
        await self.recovery.replace_for_user(
            user_id=user.id, code_hashes=[hash_recovery_code(code) for code in raw_codes]
        )
        organization = await self.organizations.get_by_id(user.organization_id)
        await self.email.queue_mfa_notification(
            user=user,
            organization_id=user.organization_id,
            organization_name=organization.name if organization else "",
            enabled=True,
        )
        await self.audit.record(
            organization_id=user.organization_id,
            action="auth.mfa.enabled",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.events.record(
            event_type="mfa.enabled",
            organization_id=user.organization_id,
            user_id=user.id,
            severity="info",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return raw_codes

    async def disable(
        self,
        *,
        user: User,
        password: str,
        code: str,
        recovery_code: str | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> None:
        await self._require_reauthentication(
            user, password, code, recovery_code, ip_address, user_agent
        )
        await self.mfa.delete_for_user(user.id)
        await self.recovery.replace_for_user(user_id=user.id, code_hashes=[])
        await self.sessions.revoke_all_for_user(user.id, reason="mfa_disabled")
        organization = await self.organizations.get_by_id(user.organization_id)
        await self.email.queue_mfa_notification(
            user=user,
            organization_id=user.organization_id,
            organization_name=organization.name if organization else "",
            enabled=False,
        )
        await self.audit.record(
            organization_id=user.organization_id,
            action="auth.mfa.disabled",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.events.record(
            event_type="mfa.disabled",
            organization_id=user.organization_id,
            user_id=user.id,
            severity="warning",
            ip_address=ip_address,
            user_agent=user_agent,
        )

    async def regenerate_recovery_codes(
        self,
        *,
        user: User,
        password: str,
        code: str,
        recovery_code: str | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> list[str]:
        await self._require_reauthentication(
            user, password, code, recovery_code, ip_address, user_agent
        )
        raw_codes = generate_recovery_codes(self.settings.mfa_recovery_code_count)
        await self.recovery.replace_for_user(
            user_id=user.id, code_hashes=[hash_recovery_code(code) for code in raw_codes]
        )
        await self.audit.record(
            organization_id=user.organization_id,
            action="auth.mfa.recovery_codes_regenerated",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.events.record(
            event_type="mfa.recovery_codes_regenerated",
            organization_id=user.organization_id,
            user_id=user.id,
            severity="warning",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return raw_codes

    async def verify_challenge(
        self,
        *,
        mfa_token: str,
        code: str | None,
        recovery_code: str | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> tuple[User, Organization, object]:
        payload = decode_mfa_challenge_token(mfa_token, self.settings)
        await self.limiter.enforce(
            action="mfa-verify",
            key=payload.sub,
            limit=self.settings.mfa_verify_limit,
            window_minutes=self.settings.mfa_verify_window_minutes,
            lockout_minutes=self.settings.mfa_verify_window_minutes,
        )
        await self.limiter.enforce(
            action="mfa-verify-ip",
            key=ip_address or "unknown",
            limit=self.settings.mfa_verify_limit,
            window_minutes=self.settings.mfa_verify_window_minutes,
        )
        user = await self.users.get_global(payload.sub)
        organization = await self.organizations.get_by_id(payload.org)
        membership = await self.memberships.get_by_org_user(
            organization_id=payload.org, user_id=payload.sub
        )
        if (
            user is None
            or not user.is_active
            or organization is None
            or not organization.is_active
            or membership is None
            or membership.status != MembershipStatus.ACTIVE
        ):
            raise UnauthorizedError("The MFA challenge is no longer valid.")
        credential = await self.mfa.get_for_user(user.id)
        if credential is None or not credential.enabled:
            raise UnauthorizedError("MFA is not enabled for this account.")
        secret = self.cipher.decrypt(credential.secret_encrypted)
        verified = bool(code and verify_totp(secret, code))
        if not verified and recovery_code:
            verified = await self.recovery.use_code(
                user_id=user.id, code_hash=hash_recovery_code(recovery_code)
            )
        if not verified:
            await self.events.record(
                event_type="mfa.verification_failed",
                organization_id=organization.id,
                user_id=user.id,
                severity="warning",
                ip_address=ip_address,
                user_agent=user_agent,
            )
            await self.session.commit()
            raise UnauthorizedError("The authentication code is invalid.")
        if not await self.revoked_tokens.consume_challenge(
            jti=payload.jti,
            user_id=user.id,
            organization_id=organization.id,
            expires_at=utcnow() + timedelta(minutes=self.settings.mfa_challenge_ttl_minutes),
        ):
            raise UnauthorizedError("The MFA challenge has already been used.")
        credential.last_used_at = utcnow()
        await self.session.flush()
        await self.audit.record(
            organization_id=organization.id,
            action="auth.mfa.verified",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return user, organization, membership

    async def reset_for_member(
        self,
        *,
        organization_id: str,
        target_user_id: str,
        actor_user_id: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> None:
        membership = await self.memberships.get_by_org_user(
            organization_id=organization_id, user_id=target_user_id
        )
        if membership is None:
            raise NotFoundError("The member was not found.")
        await self.mfa.delete_for_user(target_user_id)
        await self.recovery.replace_for_user(user_id=target_user_id, code_hashes=[])
        await self.sessions.revoke_all_for_user(target_user_id, reason="mfa_admin_reset")
        await self.audit.record(
            organization_id=organization_id,
            action="auth.mfa.admin_reset",
            entity_type="user",
            entity_id=target_user_id,
            actor_user_id=actor_user_id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.events.record(
            event_type="mfa.admin_reset",
            organization_id=organization_id,
            user_id=target_user_id,
            severity="high",
            ip_address=ip_address,
            user_agent=user_agent,
        )

    async def _require_reauthentication(
        self,
        user: User,
        password: str,
        code: str,
        recovery_code: str | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> None:
        await self.limiter.enforce(
            action="mfa-reauth",
            key=user.id,
            limit=self.settings.mfa_verify_limit,
            window_minutes=self.settings.mfa_verify_window_minutes,
            lockout_minutes=self.settings.mfa_verify_window_minutes,
        )
        if not verify_password(password, user.hashed_password):
            await self._record_reauth_failure(user, ip_address, user_agent)
            raise UnauthorizedError("The password is incorrect.")
        credential = await self.mfa.get_for_user(user.id)
        if credential is None or not credential.enabled:
            raise BadRequestError("MFA is not enabled.")
        secret = self.cipher.decrypt(credential.secret_encrypted)
        if not verify_totp(secret, code):
            if not recovery_code or not await self.recovery.use_code(
                user_id=user.id, code_hash=hash_recovery_code(recovery_code)
            ):
                await self._record_reauth_failure(user, ip_address, user_agent)
                raise UnauthorizedError("The authentication code is invalid.")

    async def _record_reauth_failure(
        self, user: User, ip_address: str | None, user_agent: str | None
    ) -> None:
        await self.events.record(
            event_type="mfa.reauthentication_failed",
            organization_id=user.organization_id,
            user_id=user.id,
            severity="warning",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.session.commit()
