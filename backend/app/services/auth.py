"""Authentication, session rotation and organization membership service."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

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
from app.models.auth import AuthSession, EmailVerificationToken, PasswordResetToken
from app.models.enums import (
    ActorType,
    AuthSessionStatus,
    EmailOutboxStatus,
    InvitationStatus,
    MembershipStatus,
)
from app.models.identity import Role
from app.models.membership import OrganizationInvitation, OrganizationMembership
from app.models.organization import Organization
from app.models.user import User
from app.repositories.auth import (
    AuthSessionRepository,
    EmailVerificationTokenRepository,
    PasswordResetTokenRepository,
    RevokedAccessTokenRepository,
)
from app.repositories.base import utcnow
from app.repositories.identity import (
    PermissionRepository,
    RoleRepository,
    UserRoleRepository,
)
from app.repositories.membership import InvitationRepository, MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.security import RecoveryCodeRepository, UserMfaRepository
from app.repositories.user import UserRepository
from app.schemas.auth import (
    InvitationAccept,
    InvitationCreate,
    InvitationRead,
    MembershipRead,
    MembershipUpdate,
    MeResponse,
    OrganizationEmailSettingsUpdate,
    OrganizationRead,
    OrganizationUpdate,
    RegisterRequest,
    SessionRead,
    UserRead,
)
from app.security.encryption import SensitiveDataCipher
from app.security.mfa import hash_recovery_code, verify_totp
from app.security.passwords import hash_password, verify_password
from app.security.tokens import (
    TokenPayload,
    create_access_token,
    create_csrf_token,
    create_mfa_challenge_token,
    create_refresh_token,
    create_step_up_token,
    hash_token,
)
from app.services.email import EmailService
from app.services.operations import AuditService
from app.services.permissions import ensure_default_roles
from app.services.security import RateLimiter, SecurityEventService


@dataclass(slots=True)
class IssuedAuth:
    access_token: str
    refresh_token: str
    csrf_token: str
    session: AuthSession
    user: User
    organization: Organization
    memberships: list[MembershipRead]
    roles: list[str]
    permissions: list[str]
    email_status: str | None = None
    email_outbox_id: str | None = None
    mfa_enabled: bool = False
    mfa_enrollment_required: bool = False


@dataclass(slots=True)
class MfaChallenge:
    mfa_token: str
    expires_in: int
    user: User
    organization: Organization
    mfa_enrollment_required: bool = False


class AuthService:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.users = UserRepository(session)
        self.organizations = OrganizationRepository(session)
        self.memberships = MembershipRepository(session)
        self.invitations = InvitationRepository(session)
        self.sessions = AuthSessionRepository(session)
        self.revoked = RevokedAccessTokenRepository(session)
        self.roles = RoleRepository(session)
        self.permissions = PermissionRepository(session)
        self.assignments = UserRoleRepository(session)
        self.password_resets = PasswordResetTokenRepository(session)
        self.email_verifications = EmailVerificationTokenRepository(session)
        self.mfa_credentials = UserMfaRepository(session)
        self.recovery_codes = RecoveryCodeRepository(session)
        self.mfa_cipher = SensitiveDataCipher.from_settings(settings, domain="mfa-secret")
        self.smtp_cipher = SensitiveDataCipher.from_settings(
            settings, domain="organization-smtp"
        )
        self.audit = AuditService(session)
        self.email = EmailService(session, settings=settings)
        self.limiter = RateLimiter(session, settings=settings)
        self.events = SecurityEventService(session, settings=settings)

    async def register(
        self,
        payload: RegisterRequest,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedAuth:
        await self.limiter.enforce(
            action="register-ip",
            key=ip_address or "unknown",
            limit=self.settings.registration_ip_limit,
            window_minutes=self.settings.registration_ip_window_minutes,
        )
        slug = payload.organization_slug.lower()
        if await self.organizations.get_by_slug(slug) is not None:
            raise ConflictError("That organization slug is already in use.")
        organization = await self.organizations.create(
            name=payload.organization_name.strip(), slug=slug
        )
        email = payload.email.lower().strip()
        if await self.users.list_by_email_global(email):
            raise ConflictError(
                "An account with that email already exists. Ask an administrator "
                "to invite it to this organization."
            )
        user = await self.users.create(
            organization_id=organization.id,
            email=email,
            hashed_password=hash_password(payload.password),
            full_name=payload.full_name,
        )
        membership = await self.memberships.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=user.id,
                status=MembershipStatus.ACTIVE,
            )
        )
        roles = await ensure_default_roles(self.session, organization_id=organization.id)
        await self.assignments.assign(
            organization_id=organization.id,
            user_id=user.id,
            role_id=roles["owner"].id,
        )
        verification_token = await self._create_email_verification(user)
        outbox = await self.email.queue_email_verification(
            user=user,
            token=verification_token,
            organization_id=organization.id,
            organization_name=organization.name,
        )
        await self.audit.record(
            organization_id=organization.id,
            action="auth.register",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        issued = await self._issue_for_user(
            user,
            organization,
            membership=membership,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        issued.email_status = outbox.status.value
        issued.email_outbox_id = outbox.id
        return issued

    async def login(
        self,
        *,
        email: str,
        password: str,
        organization_slug: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedAuth | MfaChallenge:
        normalized = email.lower().strip()
        await self.limiter.enforce(
            action="login-ip",
            key=ip_address or "unknown",
            limit=self.settings.login_ip_limit,
            window_minutes=self.settings.login_ip_window_minutes,
        )
        await self.limiter.enforce(
            action="login-account",
            key=normalized,
            limit=self.settings.login_account_limit,
            window_minutes=self.settings.login_account_window_minutes,
        )
        candidates: list[tuple[User, Organization]] = []
        if organization_slug:
            organization = await self.organizations.get_by_slug(organization_slug.lower())
            if organization is not None:
                for user in await self.users.list_by_email_global(normalized):
                    membership = await self.memberships.get_by_org_user(
                        organization_id=organization.id, user_id=user.id
                    )
                    if (
                        membership is not None
                        and membership.status == MembershipStatus.ACTIVE
                    ):
                        candidates.append((user, organization))
        else:
            for user in await self.users.list_by_email_global(normalized):
                organization = await self.organizations.get_by_id(user.organization_id)
                if organization is not None:
                    membership = await self.memberships.get_by_org_user(
                        organization_id=organization.id, user_id=user.id
                    )
                    if (
                        membership is not None
                        and membership.status == MembershipStatus.ACTIVE
                    ):
                        candidates.append((user, organization))

        generic_failure = "The email or password is incorrect."
        if len(candidates) > 1:
            await self._audit_login_failure(None, ip_address, user_agent, "multiple_orgs")
            raise UnauthorizedError(generic_failure)
        if not candidates:
            await self._audit_login_failure(None, ip_address, user_agent)
            raise UnauthorizedError(generic_failure)

        user, organization = candidates[0]
        if user.locked_until is not None and user.locked_until > utcnow():
            await self._audit_login_failure(
                user, ip_address, user_agent, "account_locked"
            )
            raise UnauthorizedError(generic_failure)
        if not verify_password(password, user.hashed_password):
            await self._audit_login_failure(user, ip_address, user_agent)
            raise UnauthorizedError(generic_failure)
        if not user.is_active:
            await self._audit_login_failure(user, ip_address, user_agent, "inactive_user")
            raise UnauthorizedError(generic_failure)
        if not organization.is_active:
            await self._audit_login_failure(user, ip_address, user_agent, "inactive_org")
            raise UnauthorizedError(generic_failure)
        if self.settings.require_email_verification and user.email_verified_at is None:
            await self._audit_login_failure(user, ip_address, user_agent, "unverified_email")
            raise UnauthorizedError(generic_failure)

        membership = await self.memberships.get_by_org_user(
            organization_id=organization.id, user_id=user.id
        )
        if membership is None or membership.status != MembershipStatus.ACTIVE:
            await self._audit_login_failure(
                user, ip_address, user_agent, "inactive_membership"
            )
            raise UnauthorizedError(generic_failure)

        await self.users.mark_login(user, when=utcnow())
        if user.last_login_ip and user.last_login_ip != ip_address:
            await self.events.record(
                event_type="auth.new_login_device",
                organization_id=organization.id,
                user_id=user.id,
                severity="warning",
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"previous_ip": user.last_login_ip},
            )
        user.last_login_ip = ip_address
        user.last_login_user_agent = user_agent
        user.failed_login_count = 0
        user.locked_until = None
        await self.limiter.reset(action="login-account", key=user.email)
        await self.session.flush()
        await self.audit.record(
            organization_id=organization.id,
            action="auth.login.succeeded",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        credential = await self.mfa_credentials.get_for_user(user.id)
        mfa_enrollment_required = bool(
            getattr(organization, "mfa_required", False)
            and (credential is None or not credential.enabled)
        )
        if credential is not None and credential.enabled:
            await self.audit.record(
                organization_id=organization.id,
                action="auth.mfa.challenge_issued",
                entity_type="user",
                entity_id=user.id,
                actor_user_id=user.id,
                request_id=get_request_id(),
                ip_address=ip_address,
                user_agent=user_agent,
            )
            return MfaChallenge(
                mfa_token=create_mfa_challenge_token(
                    subject=user.id,
                    organization_id=organization.id,
                    settings=self.settings,
                ),
                expires_in=self.settings.mfa_challenge_ttl_minutes * 60,
                user=user,
                organization=organization,
                mfa_enrollment_required=mfa_enrollment_required,
            )
        issued = await self._issue_for_user(
            user,
            organization,
            membership=membership,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        issued.mfa_enrollment_required = mfa_enrollment_required
        return issued

    async def complete_mfa(
        self,
        *,
        mfa_token: str,
        code: str | None,
        recovery_code: str | None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedAuth:
        from app.services.mfa import MfaService

        user, organization, membership = await MfaService(
            self.session, settings=self.settings
        ).verify_challenge(
            mfa_token=mfa_token,
            code=code,
            recovery_code=recovery_code,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.users.mark_login(user, when=utcnow())
        issued = await self._issue_for_user(
            user,
            organization,
            membership=membership,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        issued.mfa_enrollment_required = bool(
            getattr(organization, "mfa_required", False)
        )
        return issued

    async def refresh(
        self,
        refresh_token: str,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedAuth:
        await self.limiter.enforce(
            action="refresh-ip",
            key=ip_address or "unknown",
            limit=self.settings.refresh_ip_limit,
            window_minutes=self.settings.refresh_window_minutes,
        )
        session = await self.sessions.get_by_hash(
            hash_token(refresh_token), for_update=True
        )
        if session is None:
            raise UnauthorizedError("The refresh token is invalid.")
        if session.status != AuthSessionStatus.ACTIVE:
            await self.sessions.revoke_family(session.family_id, reason="reuse_detected")
            await self._audit_session(
                session, "auth.refresh.reuse_detected", ip_address, user_agent
            )
            await self.session.commit()
            raise UnauthorizedError("The refresh token has already been used.")
        if session.expires_at <= utcnow():
            await self.sessions.mark_expired(session)
            await self.sessions.revoke_family(session.family_id, reason="expired")
            await self.session.commit()
            raise UnauthorizedError("The refresh token has expired.")

        user = await self.users.get_global(session.user_id)
        organization = await self.organizations.get_by_id(session.organization_id)
        membership = await self.memberships.get_by_org_user(
            organization_id=session.organization_id, user_id=session.user_id
        )
        if (
            user is None
            or not user.is_active
            or organization is None
            or not organization.is_active
            or membership is None
            or membership.status != MembershipStatus.ACTIVE
        ):
            await self.sessions.revoke_family(session.family_id, reason="principal_invalid")
            await self.session.commit()
            raise UnauthorizedError("The session is no longer valid.")

        replacement, raw_refresh = await self._create_session(
            user,
            organization,
            family_id=session.family_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.sessions.mark_replaced(session, replacement.id)
        await self.audit.record(
            organization_id=organization.id,
            action="auth.refresh",
            entity_type="auth_session",
            entity_id=replacement.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return await self._bundle(
            user,
            organization,
            replacement,
            raw_refresh,
            membership=membership,
        )

    async def logout(
        self,
        *,
        refresh_token: str | None,
        payload: TokenPayload,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        if refresh_token:
            session = await self.sessions.get_by_hash(hash_token(refresh_token))
            if session is not None:
                await self.sessions.revoke_family(session.family_id, reason="logout")
        await self.revoked.revoke(
            jti=payload.jti,
            user_id=payload.sub,
            organization_id=payload.org,
            expires_at=datetime.fromtimestamp(payload.exp, tz=UTC).replace(tzinfo=None),
            session_id=payload.sid,
            reason="logout",
        )
        await self.audit.record(
            organization_id=payload.org,
            action="auth.logout",
            entity_type="user",
            entity_id=payload.sub,
            actor_user_id=payload.sub,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )

    async def logout_all(
        self,
        *,
        user_id: str,
        organization_id: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> int:
        count = await self.sessions.revoke_all_for_user(user_id, reason="logout_all")
        await self.audit.record(
            organization_id=organization_id,
            action="auth.logout_all",
            entity_type="user",
            entity_id=user_id,
            actor_user_id=user_id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return count

    async def switch_organization(
        self,
        *,
        user_id: str,
        target_organization_id: str,
        current_session_id: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedAuth:
        user = await self.users.get_global(user_id)
        organization = await self.organizations.get_by_id(target_organization_id)
        membership = await self.memberships.get_by_org_user(
            organization_id=target_organization_id, user_id=user_id
        )
        if (
            user is None
            or not user.is_active
            or organization is None
            or not organization.is_active
            or membership is None
            or membership.status != MembershipStatus.ACTIVE
        ):
            raise ForbiddenError("You are not an active member of that organization.")
        current = await self.sessions.get_by_id(current_session_id)
        if current is not None:
            await self.sessions.revoke_family(current.family_id, reason="organization_switch")
        await self.audit.record(
            organization_id=target_organization_id,
            action="auth.organization.switch",
            entity_type="organization",
            entity_id=target_organization_id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return await self._issue_for_user(
            user,
            organization,
            membership=membership,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    async def request_password_reset(
        self, *, email: str, ip_address: str | None = None
    ) -> list[tuple[User, str]]:
        normalized = email.lower().strip()
        await self.limiter.enforce(
            action="password-reset-ip",
            key=ip_address or "unknown",
            limit=self.settings.password_reset_ip_limit,
            window_minutes=self.settings.password_reset_window_minutes,
        )
        await self.limiter.enforce(
            action="password-reset-email",
            key=normalized,
            limit=self.settings.password_reset_email_limit,
            window_minutes=self.settings.password_reset_window_minutes,
        )
        issued: list[tuple[User, str]] = []
        for user in await self.users.list_by_email_global(normalized):
            recent = await self.email.recent_for_user(
                template="password_reset", user_id=user.id
            )
            if recent is not None and recent.status != EmailOutboxStatus.FAILED:
                continue
            raw = await self._create_password_reset(user, ip_address=ip_address)
            organization = await self.organizations.get_by_id(user.organization_id)
            await self.email.queue_password_reset(
                user=user,
                token=raw,
                organization_name=organization.name if organization else "",
            )
            issued.append((user, raw))
        return issued

    async def confirm_password_reset(
        self,
        *,
        token: str,
        new_password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> User:
        record = await self.password_resets.get_by_hash(hash_token(token), for_update=True)
        if record is None or record.used_at is not None or record.expires_at <= utcnow():
            raise BadRequestError("The password reset token is invalid or expired.")
        user = await self.users.get_global(record.user_id)
        if (
            user is None
            or not user.is_active
            or record.action != "password_reset"
            or (
                record.organization_id is not None
                and record.organization_id != user.organization_id
            )
        ):
            raise BadRequestError("The password reset token is invalid or expired.")
        await self.users.set_password(user, hashed_password=hash_password(new_password))
        record.used_at = utcnow()
        await self.password_resets.invalidate_for_user(user.id)
        await self.sessions.revoke_all_for_user(user.id, reason="password_reset")
        await self.events.record(
            event_type="auth.password_reset",
            organization_id=user.organization_id,
            user_id=user.id,
            severity="warning",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.audit.record(
            organization_id=user.organization_id,
            action="auth.password_reset.completed",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return user

    async def request_email_verification(
        self, *, user: User, ip_address: str | None = None
    ) -> str:
        await self.limiter.enforce(
            action="email-verification-user",
            key=user.id,
            limit=self.settings.email_verification_limit,
            window_minutes=self.settings.email_verification_window_minutes,
        )
        await self.limiter.enforce(
            action="email-verification-ip",
            key=ip_address or "unknown",
            limit=self.settings.email_verification_limit,
            window_minutes=self.settings.email_verification_window_minutes,
        )
        recent = await self.email.recent_for_user(
            template="verify_email", user_id=user.id
        )
        if recent is not None and recent.status != EmailOutboxStatus.FAILED:
            return ""
        raw = await self._create_email_verification(user)
        organization = await self.organizations.get_by_id(user.organization_id)
        await self.email.queue_email_verification(
            user=user,
            token=raw,
            organization_id=user.organization_id,
            organization_name=organization.name if organization else "",
        )
        await self.audit.record(
            organization_id=user.organization_id,
            action="auth.email_verification.requested",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
        )
        return raw

    async def confirm_email_verification(
        self,
        *,
        token: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> User:
        record = await self.email_verifications.get_by_hash(
            hash_token(token), for_update=True
        )
        if record is None or record.verified_at is not None or record.expires_at <= utcnow():
            raise BadRequestError("The verification token is invalid or expired.")
        user = await self.users.get_global(record.user_id)
        if (
            user is None
            or record.action != "email_verification"
            or (
                record.organization_id is not None
                and record.organization_id != user.organization_id
            )
        ):
            raise BadRequestError("The verification token is invalid or expired.")
        user.email_verified_at = utcnow()
        record.verified_at = utcnow()
        await self.session.flush()
        await self.events.record(
            event_type="auth.email_verified",
            organization_id=user.organization_id,
            user_id=user.id,
            severity="info",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.audit.record(
            organization_id=user.organization_id,
            action="auth.email_verification.completed",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return user

    async def update_organization(
        self,
        *,
        organization_id: str,
        payload: OrganizationUpdate,
        actor_user_id: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Organization:
        organization = await self.organizations.get_by_id(organization_id)
        if organization is None:
            raise NotFoundError("The organization was not found.")
        values = payload.model_dump(exclude_unset=True)
        if values.get("mfa_required") is True:
            actor_mfa = await self.mfa_credentials.get_for_user(actor_user_id)
            if actor_mfa is None or not actor_mfa.enabled:
                raise ForbiddenError(
                    "Enroll in MFA before requiring it for the organization."
                )
        for key, value in values.items():
            setattr(organization, key, value)
        await self.session.flush()
        await self.audit.record(
            organization_id=organization.id,
            action="organization.updated",
            entity_type="organization",
            entity_id=organization.id,
            actor_user_id=actor_user_id,
            after={key: value for key, value in values.items()},
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return organization

    async def update_email_settings(
        self,
        *,
        organization_id: str,
        payload: OrganizationEmailSettingsUpdate,
        actor_user_id: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Organization:
        organization = await self.organizations.get_by_id(organization_id)
        if organization is None:
            raise NotFoundError("The organization was not found.")
        values = payload.model_dump(
            exclude_unset=True, exclude={"smtp_password", "clear_smtp_password"}
        )
        if payload.clear_smtp_password:
            organization.smtp_password_encrypted = None
        elif payload.smtp_password is not None:
            organization.smtp_password_encrypted = self.smtp_cipher.encrypt(
                payload.smtp_password.get_secret_value()
            )
        for key, value in values.items():
            setattr(organization, key, value)
        if organization.smtp_use_tls and organization.smtp_use_ssl:
            raise BadRequestError("Choose STARTTLS or implicit SSL, not both.")
        if organization.smtp_enabled and not organization.smtp_host:
            raise BadRequestError("SMTP_HOST is required when tenant SMTP is enabled.")
        if organization.smtp_enabled and not organization.smtp_password_encrypted:
            raise BadRequestError("An SMTP password is required when tenant SMTP is enabled.")
        await self.session.flush()
        await self.audit.record(
            organization_id=organization.id,
            action="organization.email_settings_updated",
            entity_type="organization",
            entity_id=organization.id,
            actor_user_id=actor_user_id,
            after={key: value for key, value in values.items()},
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return organization

    async def list_memberships(self, *, user_id: str) -> list[MembershipRead]:
        return await self._membership_reads(user_id)

    async def list_organization_members(
        self, *, organization_id: str
    ) -> list[MembershipRead]:
        return [
            await self._membership_read(member)
            for member in await self.memberships.list_for_org(
                organization_id=organization_id
            )
        ]

    async def _actor_role_slugs(self, *, organization_id: str, actor_user_id: str) -> set[str]:
        roles = await self.assignments.list_roles_for_user(
            organization_id=organization_id, user_id=actor_user_id
        )
        return {role.slug for role in roles}

    async def _assert_can_assign_role(
        self, *, organization_id: str, actor_user_id: str, role: Role
    ) -> None:
        actor_roles = await self._actor_role_slugs(
            organization_id=organization_id, actor_user_id=actor_user_id
        )
        if role.slug == "superadmin" and "superadmin" not in actor_roles:
            raise ForbiddenError("Only a platform administrator can assign that role.")
        if role.slug == "owner" and not ({"owner", "superadmin"} & actor_roles):
            raise ForbiddenError("Only an owner can assign the owner role.")
        actor_permissions = await self.permissions.codes_for_user(
            organization_id=organization_id, user_id=actor_user_id
        )
        role_permissions = {
            permission.code
            for permission in await self.roles.list_permissions(role_id=role.id)
        }
        if not role_permissions.issubset(actor_permissions):
            raise ForbiddenError("You cannot grant permissions you do not hold.")

    async def _assert_can_manage_target(
        self, *, organization_id: str, actor_user_id: str, target_user_id: str
    ) -> None:
        target_roles = await self._actor_role_slugs(
            organization_id=organization_id, actor_user_id=target_user_id
        )
        actor_roles = await self._actor_role_slugs(
            organization_id=organization_id, actor_user_id=actor_user_id
        )
        if "superadmin" in target_roles and "superadmin" not in actor_roles:
            raise ForbiddenError("Only a platform administrator can manage that account.")
        if "owner" in target_roles and not ({"owner", "superadmin"} & actor_roles):
            raise ForbiddenError("Only an owner can manage an owner account.")
        actor_permissions = await self.permissions.codes_for_user(
            organization_id=organization_id, user_id=actor_user_id
        )
        target_permissions = await self.permissions.codes_for_user(
            organization_id=organization_id, user_id=target_user_id
        )
        if not target_permissions.issubset(actor_permissions):
            raise ForbiddenError("You cannot manage a member with permissions you do not hold.")

    async def update_membership(
        self,
        *,
        organization_id: str,
        membership_id: str,
        payload: MembershipUpdate,
        actor_user_id: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> MembershipRead:
        membership = await self.memberships.get(
            organization_id=organization_id, entity_id=membership_id
        )
        if membership is None:
            raise NotFoundError("The membership was not found.")
        if payload.status != MembershipStatus.ACTIVE:
            await self._assert_can_manage_target(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                target_user_id=membership.user_id,
            )
            role_slugs = {
                role.slug
                for role in await self.assignments.list_roles_for_user(
                    organization_id=organization_id, user_id=membership.user_id
                )
            }
            if (
                role_slugs & {"owner", "admin", "superadmin"}
                and await self.memberships.count_active_administrators(
                    organization_id=organization_id
                )
                <= 1
            ):
                raise ConflictError("The last active administrator cannot be deactivated.")
        membership.status = payload.status
        await self.session.flush()
        if payload.status != MembershipStatus.ACTIVE:
            await self.sessions.revoke_all_for_user(
                membership.user_id, reason="membership_deactivated"
            )
        await self.events.record(
            event_type="membership.status_changed",
            organization_id=organization_id,
            user_id=membership.user_id,
            severity="warning" if payload.status != MembershipStatus.ACTIVE else "info",
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"status": payload.status.value},
        )
        await self.audit.record(
            organization_id=organization_id,
            action="membership.updated",
            entity_type="organization_membership",
            entity_id=membership.id,
            actor_user_id=actor_user_id,
            after={"status": payload.status.value},
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return await self._membership_read(membership)

    async def invite_member(
        self,
        *,
        organization_id: str,
        payload: InvitationCreate,
        invited_by_user_id: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[InvitationRead, str]:
        role: Role | None = None
        if payload.role_id is not None:
            role = await self.roles.get(
                organization_id=organization_id, entity_id=payload.role_id
            )
            if role is None:
                raise NotFoundError("The role was not found.")
            await self._assert_can_assign_role(
                organization_id=organization_id,
                actor_user_id=invited_by_user_id,
                role=role,
            )
        raw = create_refresh_token()
        invitation = await self.invitations.add(
            OrganizationInvitation(
                organization_id=organization_id,
                email=payload.email.lower().strip(),
                role_id=role.id if role else None,
                token_hash=hash_token(raw),
                expires_at=utcnow()
                + timedelta(days=self.settings.invitation_ttl_days),
                invited_by_user_id=invited_by_user_id,
            )
        )
        organization = await self.organizations.get_by_id(organization_id)
        inviter = await self.users.get_global(invited_by_user_id)
        outbox = await self.email.queue_invitation(
            invitation=invitation,
            token=raw,
            organization_name=organization.name if organization else "",
            inviter_name=inviter.full_name if inviter else None,
        )
        await self.audit.record(
            organization_id=organization_id,
            action="membership.invited",
            entity_type="organization_invitation",
            entity_id=invitation.id,
            actor_user_id=invited_by_user_id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.events.record(
            event_type="membership.invited",
            organization_id=organization_id,
            user_id=invited_by_user_id,
            severity="info",
            metadata={"invitation_id": invitation.id},
        )
        read = InvitationRead.model_validate(invitation)
        read.email_status = outbox.status.value
        read.email_outbox_id = outbox.id
        return read, raw

    async def list_invitations(self, *, organization_id: str) -> list[InvitationRead]:
        return [
            InvitationRead.model_validate(item)
            for item in await self.invitations.list_for_org(
                organization_id=organization_id
            )
        ]

    async def revoke_invitation(
        self,
        *,
        organization_id: str,
        invitation_id: str,
        actor_user_id: str,
    ) -> InvitationRead:
        invitation = await self.invitations.get(
            organization_id=organization_id, entity_id=invitation_id
        )
        if invitation is None:
            raise NotFoundError("The invitation was not found.")
        if invitation.status != InvitationStatus.PENDING:
            raise ConflictError("Only a pending invitation can be revoked.")
        invitation.status = InvitationStatus.REVOKED
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="membership.invitation_revoked",
            entity_type="organization_invitation",
            entity_id=invitation.id,
            actor_user_id=actor_user_id,
            request_id=get_request_id(),
        )
        return InvitationRead.model_validate(invitation)

    async def accept_invitation(
        self,
        *,
        payload: InvitationAccept,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> IssuedAuth:
        await self.limiter.enforce(
            action="invitation-accept-ip",
            key=ip_address or "unknown",
            limit=self.settings.invitation_accept_ip_limit,
            window_minutes=self.settings.invitation_accept_window_minutes,
        )
        invitation = await self.invitations.get_by_hash(
            hash_token(payload.token), for_update=True
        )
        if (
            invitation is None
            or invitation.status != InvitationStatus.PENDING
            or invitation.expires_at <= utcnow()
        ):
            raise BadRequestError("The invitation is invalid or expired.")
        organization = await self.organizations.get_by_id(invitation.organization_id)
        if organization is None or not organization.is_active:
            raise BadRequestError("The invitation organization is not active.")
        existing = await self.users.list_by_email_global(invitation.email)
        user = existing[0] if existing else None
        if user is None:
            if payload.password is None:
                raise BadRequestError("A password is required to accept this invitation.")
            user = await self.users.create(
                organization_id=organization.id,
                email=invitation.email,
                hashed_password=hash_password(payload.password),
                full_name=payload.full_name,
            )
        else:
            if payload.password is None or not verify_password(
                payload.password, user.hashed_password
            ):
                raise UnauthorizedError("The invitation or password is invalid.")
            if not user.is_active:
                raise UnauthorizedError("The invitation or password is invalid.")
        membership = await self.memberships.get_by_org_user(
            organization_id=organization.id, user_id=user.id
        )
        if membership is not None and membership.status == MembershipStatus.ACTIVE:
            raise ConflictError("This user is already an active member.")
        if membership is None:
            membership = await self.memberships.add(
                OrganizationMembership(
                    organization_id=organization.id,
                    user_id=user.id,
                    status=MembershipStatus.ACTIVE,
                    invited_by_user_id=invitation.invited_by_user_id,
                )
            )
        else:
            membership.status = MembershipStatus.ACTIVE
            await self.session.flush()
        roles = await ensure_default_roles(self.session, organization_id=organization.id)
        role_id = invitation.role_id or roles["member"].id
        await self.assignments.assign(
            organization_id=organization.id, user_id=user.id, role_id=role_id
        )
        invitation.status = InvitationStatus.ACCEPTED
        invitation.accepted_by_user_id = user.id
        invitation.accepted_at = utcnow()
        await self.session.flush()
        inviter = (
            await self.users.get_global(invitation.invited_by_user_id)
            if invitation.invited_by_user_id
            else None
        )
        await self.email.queue_invitation_accepted(
            inviter=inviter,
            invitee=user,
            organization_id=organization.id,
            organization_name=organization.name,
        )
        await self.audit.record(
            organization_id=organization.id,
            action="membership.invitation_accepted",
            entity_type="organization_invitation",
            entity_id=invitation.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.events.record(
            event_type="membership.invitation_accepted",
            organization_id=organization.id,
            user_id=user.id,
            severity="info",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return await self._issue_for_user(
            user,
            organization,
            membership=membership,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    async def assign_membership_role(
        self,
        *,
        organization_id: str,
        membership_id: str,
        role_id: str,
        actor_user_id: str,
    ) -> MembershipRead:
        membership = await self.memberships.get(
            organization_id=organization_id, entity_id=membership_id
        )
        if membership is None:
            raise NotFoundError("The membership was not found.")
        role = await self.roles.get(organization_id=organization_id, entity_id=role_id)
        if role is None:
            raise NotFoundError("The role was not found.")
        await self._assert_can_assign_role(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            role=role,
        )
        await self.assignments.assign(
            organization_id=organization_id,
            user_id=membership.user_id,
            role_id=role.id,
        )
        await self.events.record(
            event_type="membership.role_changed",
            organization_id=organization_id,
            user_id=membership.user_id,
            severity="warning" if role.slug in {"owner", "admin", "superadmin"} else "info",
            metadata={"role": role.slug, "action": "assigned"},
        )
        await self.audit.record(
            organization_id=organization_id,
            action="membership.role_assigned",
            entity_type="organization_membership",
            entity_id=membership.id,
            actor_user_id=actor_user_id,
            after={"role": role.slug},
            request_id=get_request_id(),
        )
        return await self._membership_read(membership)

    async def remove_membership_role(
        self,
        *,
        organization_id: str,
        membership_id: str,
        role_id: str,
        actor_user_id: str,
    ) -> MembershipRead:
        membership = await self.memberships.get(
            organization_id=organization_id, entity_id=membership_id
        )
        if membership is None:
            raise NotFoundError("The membership was not found.")
        role = await self.roles.get(organization_id=organization_id, entity_id=role_id)
        if role is None:
            raise NotFoundError("The role was not found.")
        await self._assert_can_assign_role(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            role=role,
        )
        if (
            role.slug in {"owner", "admin", "superadmin"}
            and await self.memberships.count_active_administrators(
                organization_id=organization_id
            )
            <= 1
        ):
            raise ConflictError("The last active administrator role cannot be removed.")
        await self.assignments.remove(
            organization_id=organization_id,
            user_id=membership.user_id,
            role_id=role.id,
        )
        await self.events.record(
            event_type="membership.role_changed",
            organization_id=organization_id,
            user_id=membership.user_id,
            severity="warning" if role.slug in {"owner", "admin", "superadmin"} else "info",
            metadata={"role": role.slug, "action": "removed"},
        )
        await self.audit.record(
            organization_id=organization_id,
            action="membership.role_removed",
            entity_type="organization_membership",
            entity_id=membership.id,
            actor_user_id=actor_user_id,
            after={"role": role.slug},
            request_id=get_request_id(),
        )
        return await self._membership_read(membership)

    async def resend_invitation(
        self,
        *,
        organization_id: str,
        invitation_id: str,
        actor_user_id: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> InvitationRead:
        invitation = await self.invitations.get(
            organization_id=organization_id, entity_id=invitation_id
        )
        if invitation is None:
            raise NotFoundError("The invitation was not found.")
        if invitation.status != InvitationStatus.PENDING:
            raise ConflictError("Only a pending invitation can be resent.")
        invitation.status = InvitationStatus.REVOKED
        raw = create_refresh_token()
        replacement = await self.invitations.add(
            OrganizationInvitation(
                organization_id=organization_id,
                email=invitation.email,
                role_id=invitation.role_id,
                token_hash=hash_token(raw),
                expires_at=utcnow()
                + timedelta(days=self.settings.invitation_ttl_days),
                invited_by_user_id=actor_user_id,
            )
        )
        organization = await self.organizations.get_by_id(organization_id)
        inviter = await self.users.get_global(actor_user_id)
        outbox = await self.email.queue_invitation(
            invitation=replacement,
            token=raw,
            organization_name=organization.name if organization else "",
            inviter_name=inviter.full_name if inviter else None,
        )
        await self.audit.record(
            organization_id=organization_id,
            action="membership.invitation_resent",
            entity_type="organization_invitation",
            entity_id=replacement.id,
            actor_user_id=actor_user_id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        read = InvitationRead.model_validate(replacement)
        read.email_status = outbox.status.value
        read.email_outbox_id = outbox.id
        return read

    async def unlock_member(
        self,
        *,
        organization_id: str,
        membership_id: str,
        actor_user_id: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> MembershipRead:
        membership = await self.memberships.get(
            organization_id=organization_id, entity_id=membership_id
        )
        if membership is None:
            raise NotFoundError("The membership was not found.")
        user = await self.users.get_global(membership.user_id)
        if user is None:
            raise NotFoundError("The member was not found.")
        user.failed_login_count = 0
        user.locked_until = None
        await self.limiter.reset(action="login-account", key=user.email)
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="auth.account_unlocked",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=actor_user_id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.events.record(
            event_type="auth.account_unlocked",
            organization_id=organization_id,
            user_id=user.id,
            severity="info",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return await self._membership_read(membership)

    async def member_permissions(
        self, *, organization_id: str, membership_id: str
    ) -> list[str]:
        membership = await self.memberships.get(
            organization_id=organization_id, entity_id=membership_id
        )
        if membership is None:
            raise NotFoundError("The membership was not found.")
        return sorted(
            await self._permissions(organization_id, membership.user_id)
        )

    async def list_sessions(self, *, user_id: str) -> list[SessionRead]:
        return [
            SessionRead.model_validate(item)
            for item in await self.sessions.list_active_for_user(user_id)
        ]

    async def step_up(
        self,
        *,
        user: User,
        password: str,
        code: str | None,
        recovery_code: str | None,
        session_id: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> str:
        await self.limiter.enforce(
            action="step-up",
            key=user.id,
            limit=self.settings.mfa_verify_limit,
            window_minutes=self.settings.mfa_verify_window_minutes,
            lockout_minutes=self.settings.mfa_verify_window_minutes,
        )
        if not verify_password(password, user.hashed_password):
            await self.events.record(
                event_type="step_up.failed",
                organization_id=user.organization_id,
                user_id=user.id,
                severity="warning",
                ip_address=ip_address,
                user_agent=user_agent,
            )
            await self.session.commit()
            raise UnauthorizedError("The password is incorrect.")
        credential = await self.mfa_credentials.get_for_user(user.id)
        if credential is not None and credential.enabled:
            secret = self.mfa_cipher.decrypt(credential.secret_encrypted)
            valid = bool(code and verify_totp(secret, code))
            if not valid and recovery_code:
                valid = await self.recovery_codes.use_code(
                    user_id=user.id, code_hash=hash_recovery_code(recovery_code)
                )
            if not valid:
                await self.events.record(
                    event_type="step_up.failed",
                    organization_id=user.organization_id,
                    user_id=user.id,
                    severity="warning",
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
                await self.session.commit()
                raise UnauthorizedError("The authentication code is invalid.")
        token = create_step_up_token(
            subject=user.id,
            organization_id=user.organization_id,
            session_id=session_id,
            settings=self.settings,
        )
        await self.audit.record(
            organization_id=user.organization_id,
            action="auth.step_up",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return token

    async def revoke_session(
        self,
        *,
        user_id: str,
        session_id: str,
        current_session_id: str | None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> bool:
        session = await self.sessions.get_by_id(session_id)
        if session is None or session.user_id != user_id:
            raise NotFoundError("The session was not found.")
        if session.status == AuthSessionStatus.ACTIVE:
            await self.sessions.revoke(session, reason="user_revoked")
            await self.audit.record(
                organization_id=session.organization_id,
                action="auth.session.revoked",
                entity_type="auth_session",
                entity_id=session.id,
                actor_user_id=user_id,
                request_id=get_request_id(),
                ip_address=ip_address,
                user_agent=user_agent,
            )
            await self.events.record(
                event_type="session.revoked",
                organization_id=session.organization_id,
                user_id=user_id,
                severity="info",
                ip_address=ip_address,
                user_agent=user_agent,
            )
        return session.id == current_session_id

    async def me(self, payload: TokenPayload) -> MeResponse:
        user = await self.users.get_global(payload.sub)
        organization = await self.organizations.get_by_id(payload.org)
        if user is None or organization is None:
            raise UnauthorizedError("The session principal no longer exists.")
        roles = await self._roles(payload.org, payload.sub)
        permissions = await self._permissions(payload.org, payload.sub)
        credential = await self.mfa_credentials.get_for_user(user.id)
        return MeResponse(
            user=UserRead.model_validate(user),
            organization=OrganizationRead.model_validate(organization),
            memberships=await self._membership_reads(user.id),
            roles=roles,
            permissions=sorted(permissions),
            session_id=payload.sid or "",
            mfa_enabled=bool(credential and credential.enabled),
            mfa_required=bool(organization.mfa_required),
        )

    async def _issue_for_user(
        self,
        user: User,
        organization: Organization,
        *,
        membership: OrganizationMembership,
        ip_address: str | None,
        user_agent: str | None,
    ) -> IssuedAuth:
        session, raw_refresh = await self._create_session(
            user,
            organization,
            family_id=str(uuid.uuid4()),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return await self._bundle(
            user,
            organization,
            session,
            raw_refresh,
            membership=membership,
        )

    async def _create_session(
        self,
        user: User,
        organization: Organization,
        *,
        family_id: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> tuple[AuthSession, str]:
        raw = create_refresh_token()
        session = await self.sessions.add(
            AuthSession(
                user_id=user.id,
                organization_id=organization.id,
                family_id=family_id,
                refresh_token_hash=hash_token(raw),
                expires_at=utcnow() + timedelta(days=self.settings.refresh_token_ttl_days),
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )
        return session, raw

    async def _bundle(
        self,
        user: User,
        organization: Organization,
        session: AuthSession,
        refresh_token: str,
        *,
        membership: OrganizationMembership,
    ) -> IssuedAuth:
        roles = await self._roles(organization.id, user.id)
        permissions = sorted(await self._permissions(organization.id, user.id))
        access_token = create_access_token(
            subject=user.id,
            organization_id=organization.id,
            roles=roles,
            session_id=session.id,
            settings=self.settings,
        )
        credential = await self.mfa_credentials.get_for_user(user.id)
        return IssuedAuth(
            access_token=access_token,
            refresh_token=refresh_token,
            csrf_token=create_csrf_token(),
            session=session,
            user=user,
            organization=organization,
            memberships=await self._membership_reads(user.id),
            roles=roles,
            permissions=permissions,
            mfa_enabled=bool(credential and credential.enabled),
        )

    async def _roles(self, organization_id: str, user_id: str) -> list[str]:
        return [
            role.slug
            for role in await self.assignments.list_roles_for_user(
                organization_id=organization_id, user_id=user_id
            )
        ]

    async def _permissions(self, organization_id: str, user_id: str) -> set[str]:
        return await self.permissions.codes_for_user(
            organization_id=organization_id, user_id=user_id
        )

    async def _membership_reads(self, user_id: str) -> list[MembershipRead]:
        return [
            await self._membership_read(member)
            for member in await self.memberships.list_for_user(user_id)
        ]

    async def _membership_read(
        self, membership: OrganizationMembership
    ) -> MembershipRead:
        roles = await self.assignments.list_roles_for_user(
            organization_id=membership.organization_id, user_id=membership.user_id
        )
        organization = await self.organizations.get_by_id(membership.organization_id)
        user = await self.users.get_global(membership.user_id)
        permissions = await self._permissions(
            membership.organization_id, membership.user_id
        )
        return MembershipRead(
            id=membership.id,
            organization_id=membership.organization_id,
            organization_name=organization.name if organization else "",
            organization_slug=organization.slug if organization else "",
            user_id=membership.user_id,
            email=user.email if user else "unknown@invalid",
            full_name=user.full_name if user else None,
            status=membership.status,
            joined_at=membership.joined_at,
            roles=[role.slug for role in roles],
            permissions=sorted(permissions),
        )

    async def _create_email_verification(self, user: User) -> str:
        await self.email_verifications.invalidate_for_user(user.id)
        raw = create_refresh_token()
        await self.email_verifications.add(
            EmailVerificationToken(
                user_id=user.id,
                organization_id=user.organization_id,
                action="email_verification",
                email=user.email,
                token_hash=hash_token(raw),
                expires_at=utcnow()
                + timedelta(hours=self.settings.email_verification_ttl_hours),
            )
        )
        return raw

    async def _create_password_reset(
        self, user: User, *, ip_address: str | None
    ) -> str:
        await self.password_resets.invalidate_for_user(user.id)
        raw = create_refresh_token()
        await self.password_resets.add(
            PasswordResetToken(
                user_id=user.id,
                organization_id=user.organization_id,
                action="password_reset",
                token_hash=hash_token(raw),
                expires_at=utcnow()
                + timedelta(minutes=self.settings.password_reset_ttl_minutes),
                requested_ip=ip_address,
            )
        )
        return raw

    async def _audit_login_failure(
        self,
        user: User | None,
        ip_address: str | None,
        user_agent: str | None,
        reason: str = "invalid_credentials",
    ) -> None:
        if user is not None and reason == "invalid_credentials":
            await self._record_failed_login(
                user, ip_address=ip_address, user_agent=user_agent
            )
        await self.audit.record(
            organization_id=user.organization_id if user else None,
            action="auth.login.failed",
            entity_type="user",
            entity_id=user.id if user else None,
            actor_type=ActorType.SYSTEM,
            after={"reason": reason},
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.events.record(
            event_type="auth.login_failed",
            organization_id=user.organization_id if user else None,
            user_id=user.id if user else None,
            severity="warning" if user else "info",
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"reason": reason},
        )
        await self.session.commit()

    async def _record_failed_login(
        self, user: User, *, ip_address: str | None, user_agent: str | None
    ) -> None:
        user.failed_login_count += 1
        user.last_failed_login_at = utcnow()
        if user.failed_login_count >= self.settings.login_account_limit:
            exponent = max(
                0, user.failed_login_count - self.settings.login_account_limit
            )
            lock_minutes = min(
                self.settings.login_lockout_minutes * (2**exponent),
                self.settings.login_lockout_max_minutes,
            )
            user.locked_until = utcnow() + timedelta(minutes=lock_minutes)
            await self.events.record(
                event_type="auth.account_locked",
                organization_id=user.organization_id,
                user_id=user.id,
                severity="high",
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"lockout_minutes": lock_minutes},
            )
        await self.session.flush()

    async def _audit_session(
        self,
        session: AuthSession,
        action: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> None:
        await self.audit.record(
            organization_id=session.organization_id,
            action=action,
            entity_type="auth_session",
            entity_id=session.id,
            actor_user_id=session.user_id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
