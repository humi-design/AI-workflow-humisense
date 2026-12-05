"""WebAuthn passkey registration, authentication and step-up support."""

from __future__ import annotations

import base64
import json
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.exceptions import (
    InvalidAuthenticationResponse,
    InvalidJSONStructure,
    InvalidRegistrationResponse,
)
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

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
from app.models.security import WebAuthnChallenge, WebAuthnCredential
from app.models.user import User
from app.repositories.base import utcnow
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.security import (
    WebAuthnChallengeRepository,
    WebAuthnCredentialRepository,
)
from app.repositories.user import UserRepository
from app.schemas.auth import PasskeyRead
from app.security.passwords import verify_password
from app.services.auth import AuthService, IssuedAuth
from app.services.operations import AuditService
from app.services.security import RateLimiter, SecurityEventService


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64url(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


class PasskeyService:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.users = UserRepository(session)
        self.organizations = OrganizationRepository(session)
        self.memberships = MembershipRepository(session)
        self.credentials = WebAuthnCredentialRepository(session)
        self.challenges = WebAuthnChallengeRepository(session)
        self.auth = AuthService(session, settings=settings)
        self.audit = AuditService(session)
        self.events = SecurityEventService(session, settings=settings)
        self.limiter = RateLimiter(session, settings=settings)

    @property
    def _rp_id(self) -> str:
        return self.settings.webauthn_rp_id

    @property
    def _origin(self) -> str:
        return (self.settings.webauthn_origin or self.settings.frontend_url).rstrip("/")

    def _assert_enabled(self) -> None:
        if not self.settings.webauthn_enabled:
            raise ForbiddenError("Passkeys are disabled.")

    async def _new_challenge(
        self,
        *,
        user: User,
        organization_id: str | None,
        purpose: str,
        challenge: bytes,
    ) -> WebAuthnChallenge:
        return await self.challenges.add(
            WebAuthnChallenge(
                user_id=user.id,
                organization_id=organization_id,
                challenge=_b64url(challenge),
                purpose=purpose,
                expires_at=utcnow() + timedelta(minutes=5),
            )
        )

    async def _load_challenge(
        self, *, challenge_id: str, user_id: str, purpose: str
    ) -> WebAuthnChallenge:
        challenge = await self.challenges.get_for_update(challenge_id)
        if (
            challenge is None
            or challenge.user_id != user_id
            or challenge.purpose != purpose
            or challenge.consumed_at is not None
            or challenge.expires_at <= utcnow()
        ):
            raise BadRequestError("The passkey challenge is invalid or expired.")
        return challenge

    async def list_credentials(self, *, user_id: str) -> list[PasskeyRead]:
        return [
            PasskeyRead(
                id=item.id,
                name=item.name,
                transports=list(item.transports or []),
                created_at=item.created_at,
                last_used_at=item.last_used_at,
            )
            for item in await self.credentials.list_for_user(user_id)
        ]

    async def begin_registration(
        self,
        *,
        user: User,
        password: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> tuple[str, dict]:
        self._assert_enabled()
        await self.limiter.enforce(
            action="passkey-register",
            key=user.id,
            limit=self.settings.mfa_verify_limit,
            window_minutes=self.settings.mfa_verify_window_minutes,
            lockout_minutes=self.settings.mfa_verify_window_minutes,
        )
        if not verify_password(password, user.hashed_password):
            raise UnauthorizedError("The password is incorrect.")
        existing = await self.credentials.list_for_user(user.id)
        options = generate_registration_options(
            rp_id=self._rp_id,
            rp_name=self.settings.webauthn_rp_name,
            user_name=user.email,
            user_id=user.id.encode("utf-8"),
            user_display_name=user.full_name or user.email,
            exclude_credentials=[
                PublicKeyCredentialDescriptor(id=_unb64url(item.credential_id))
                for item in existing
            ],
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=UserVerificationRequirement.PREFERRED,
            ),
        )
        challenge = await self._new_challenge(
            user=user,
            organization_id=user.organization_id,
            purpose="registration",
            challenge=options.challenge,
        )
        await self.audit.record(
            organization_id=user.organization_id,
            action="auth.passkey.registration_started",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return challenge.id, json.loads(options_to_json(options))

    async def finish_registration(
        self,
        *,
        user: User,
        challenge_id: str,
        credential: dict,
        name: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> PasskeyRead:
        self._assert_enabled()
        challenge = await self._load_challenge(
            challenge_id=challenge_id, user_id=user.id, purpose="registration"
        )
        try:
            verified = verify_registration_response(
                credential=credential,
                expected_challenge=_unb64url(challenge.challenge),
                expected_rp_id=self._rp_id,
                expected_origin=self._origin,
                require_user_verification=False,
            )
        except (
            InvalidRegistrationResponse,
            InvalidJSONStructure,
            ValueError,
            KeyError,
            TypeError,
        ) as exc:
            raise BadRequestError(
                "The passkey registration could not be verified."
            ) from exc
        credential_id = _b64url(verified.credential_id)
        if await self.credentials.get_for_user(
            user_id=user.id, credential_id=credential_id
        ):
            raise ConflictError("This passkey is already registered.")
        transports = credential.get("response", {}).get("transports", [])
        item = await self.credentials.add(
            WebAuthnCredential(
                user_id=user.id,
                credential_id=credential_id,
                public_key=verified.credential_public_key,
                sign_count=verified.sign_count,
                transports=[str(value) for value in transports if isinstance(value, str)],
                name=name.strip() or "Passkey",
                aaguid=str(verified.aaguid) if verified.aaguid else None,
            )
        )
        challenge.consumed_at = utcnow()
        await self.events.record(
            event_type="passkey.registered",
            organization_id=user.organization_id,
            user_id=user.id,
            severity="info",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.audit.record(
            organization_id=user.organization_id,
            action="auth.passkey.registered",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            after={"passkey_id": item.id, "name": item.name},
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return PasskeyRead(
            id=item.id,
            name=item.name,
            transports=list(item.transports or []),
            created_at=item.created_at,
            last_used_at=item.last_used_at,
        )

    async def begin_authentication(
        self,
        *,
        email: str,
        organization_slug: str | None,
        ip_address: str | None,
    ) -> tuple[str, dict, str]:
        self._assert_enabled()
        normalized = email.lower().strip()
        await self.limiter.enforce(
            action="passkey-login",
            key=normalized,
            limit=self.settings.login_account_limit,
            window_minutes=self.settings.login_account_window_minutes,
        )
        user = await self.users.get_by_email_global(normalized)
        if user is None or not user.is_active:
            raise UnauthorizedError("No passkey is registered for that account.")
        memberships = [
            item
            for item in await self.memberships.list_for_user(user.id)
            if item.status == MembershipStatus.ACTIVE
        ]
        membership = None
        for item in memberships:
            organization = await self.organizations.get_by_id(item.organization_id)
            if organization is None or not organization.is_active:
                continue
            if organization_slug and organization.slug != organization_slug:
                continue
            membership = (item, organization)
            break
        if membership is None:
            raise UnauthorizedError("No passkey is registered for that account.")
        credentials = await self.credentials.list_for_user(user.id)
        if not credentials:
            raise UnauthorizedError("No passkey is registered for that account.")
        options = generate_authentication_options(
            rp_id=self._rp_id,
            allow_credentials=[
                PublicKeyCredentialDescriptor(id=_unb64url(item.credential_id))
                for item in credentials
            ],
            user_verification=UserVerificationRequirement.PREFERRED,
        )
        challenge = await self._new_challenge(
            user=user,
            organization_id=membership[1].id,
            purpose="authentication",
            challenge=options.challenge,
        )
        return challenge.id, json.loads(options_to_json(options)), membership[1].name

    async def finish_authentication(
        self,
        *,
        challenge_id: str,
        credential: dict,
        ip_address: str | None,
        user_agent: str | None,
    ) -> IssuedAuth:
        self._assert_enabled()
        challenge = await self.challenges.get_for_update(challenge_id)
        if (
            challenge is None
            or challenge.purpose != "authentication"
            or challenge.consumed_at is not None
            or challenge.expires_at <= utcnow()
            or challenge.organization_id is None
        ):
            raise BadRequestError("The passkey challenge is invalid or expired.")
        user = await self.users.get_global(challenge.user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("The account is not active.")
        raw_id = credential.get("id") or credential.get("rawId")
        if not isinstance(raw_id, str):
            raise BadRequestError("The passkey response is invalid.")
        stored = await self.credentials.get_for_user(
            user_id=user.id, credential_id=raw_id
        )
        if stored is None:
            raise UnauthorizedError("The passkey is not registered.")
        try:
            verified = verify_authentication_response(
                credential=credential,
                expected_challenge=_unb64url(challenge.challenge),
                expected_rp_id=self._rp_id,
                expected_origin=self._origin,
                credential_public_key=stored.public_key,
                credential_current_sign_count=stored.sign_count,
                require_user_verification=False,
            )
        except (
            InvalidAuthenticationResponse,
            InvalidJSONStructure,
            ValueError,
            KeyError,
            TypeError,
        ) as exc:
            raise UnauthorizedError("The passkey assertion is invalid.") from exc
        stored.sign_count = max(stored.sign_count, verified.new_sign_count)
        stored.last_used_at = utcnow()
        challenge.consumed_at = utcnow()
        organization = await self.organizations.get_by_id(challenge.organization_id)
        if organization is None or not organization.is_active:
            raise ForbiddenError("The organization is not active.")
        membership = await self.memberships.get_by_org_user(
            organization_id=organization.id, user_id=user.id
        )
        if membership is None or membership.status != MembershipStatus.ACTIVE:
            raise ForbiddenError("Your organization membership is not active.")
        issued = await self.auth.issue_for_user(
            user,
            organization,
            membership=membership,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.audit.record(
            organization_id=organization.id,
            action="auth.passkey.login",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.events.record(
            event_type="passkey.login",
            organization_id=organization.id,
            user_id=user.id,
            severity="info",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return issued

    async def delete_credential(
        self,
        *,
        user: User,
        credential_id: str,
        password: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> None:
        await self.limiter.enforce(
            action="passkey-delete",
            key=user.id,
            limit=self.settings.mfa_verify_limit,
            window_minutes=self.settings.mfa_verify_window_minutes,
            lockout_minutes=self.settings.mfa_verify_window_minutes,
        )
        if not verify_password(password, user.hashed_password):
            raise UnauthorizedError("The password is incorrect.")
        item = await self.credentials.get_by_id(credential_id)
        if item is None or item.user_id != user.id:
            raise NotFoundError("The passkey was not found.")
        await self.credentials.delete(item)
        await self.audit.record(
            organization_id=user.organization_id,
            action="auth.passkey.deleted",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            after={"passkey_id": credential_id},
            request_id=get_request_id(),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.events.record(
            event_type="passkey.deleted",
            organization_id=user.organization_id,
            user_id=user.id,
            severity="warning",
            ip_address=ip_address,
            user_agent=user_agent,
        )
