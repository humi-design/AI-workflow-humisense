"""Authentication, membership and session contracts."""

from __future__ import annotations

from datetime import datetime

from pydantic import EmailStr, Field, SecretStr

from app.models.enums import InvitationStatus, MembershipStatus, OrganizationStatus
from app.schemas.common import APIModel


class RegisterRequest(APIModel):
    organization_name: str = Field(min_length=1, max_length=160)
    organization_slug: str = Field(
        min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]*$"
    )
    email: EmailStr
    password: str = Field(min_length=10, max_length=256)
    full_name: str | None = Field(default=None, max_length=160)


class LoginRequest(APIModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    organization_slug: str | None = Field(
        default=None, min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]*$"
    )


class SwitchOrganizationRequest(APIModel):
    organization_id: str


class UserRead(APIModel):
    id: str
    organization_id: str
    email: EmailStr
    full_name: str | None = None
    is_active: bool
    is_superuser: bool
    email_verified_at: datetime | None = None
    last_login_at: datetime | None = None
    created_at: datetime


class OrganizationRead(APIModel):
    id: str
    name: str
    slug: str
    is_active: bool
    status: OrganizationStatus
    mfa_required: bool
    brand_name: str | None = None
    brand_primary_color: str | None = None
    brand_logo_url: str | None = None
    smtp_enabled: bool = False
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    smtp_configured: bool = False
    email_from_address: EmailStr | None = None
    email_from_name: str | None = None
    archived_at: datetime | None = None
    created_at: datetime


class OrganizationUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    mfa_required: bool | None = None
    brand_name: str | None = Field(default=None, max_length=160)
    brand_primary_color: str | None = Field(
        default=None, pattern=r"^#[0-9a-fA-F]{6}$"
    )
    brand_logo_url: str | None = Field(default=None, max_length=500)


class OrganizationEmailSettingsUpdate(APIModel):
    smtp_enabled: bool | None = None
    smtp_host: str | None = Field(default=None, max_length=255)
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_username: str | None = Field(default=None, max_length=255)
    smtp_password: SecretStr | None = Field(default=None, min_length=1, max_length=512)
    clear_smtp_password: bool = False
    smtp_use_tls: bool | None = None
    smtp_use_ssl: bool | None = None
    email_from_address: EmailStr | None = None
    email_from_name: str | None = Field(default=None, max_length=160)
    brand_name: str | None = Field(default=None, max_length=160)
    brand_primary_color: str | None = Field(
        default=None, pattern=r"^#[0-9a-fA-F]{6}$"
    )
    brand_logo_url: str | None = Field(default=None, max_length=500)


class MembershipRead(APIModel):
    id: str
    organization_id: str
    organization_name: str
    organization_slug: str
    user_id: str
    email: EmailStr
    full_name: str | None = None
    status: MembershipStatus
    joined_at: datetime
    roles: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)


class SessionRead(APIModel):
    id: str
    organization_id: str
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None = None
    ip_address: str | None = None
    user_agent: str | None = None


class AuthResponse(APIModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    csrf_token: str
    session_id: str
    user: UserRead
    organization: OrganizationRead
    memberships: list[MembershipRead]
    roles: list[str]
    permissions: list[str]
    email_status: str | None = None
    email_outbox_id: str | None = None
    mfa_enabled: bool = False
    mfa_enrollment_required: bool = False


class MfaChallengeResponse(APIModel):
    mfa_required: bool = True
    mfa_token: str
    expires_in: int
    user: UserRead
    organization: OrganizationRead
    mfa_enrollment_required: bool = False


class MeResponse(APIModel):
    user: UserRead
    organization: OrganizationRead
    memberships: list[MembershipRead]
    roles: list[str]
    permissions: list[str]
    session_id: str
    mfa_enabled: bool = False
    mfa_required: bool = False


class RefreshResponse(APIModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    csrf_token: str
    session_id: str
    user: UserRead
    organization: OrganizationRead
    memberships: list[MembershipRead]
    roles: list[str]
    permissions: list[str]
    email_status: str | None = None
    email_outbox_id: str | None = None
    mfa_enabled: bool = False
    mfa_enrollment_required: bool = False


class CsrfResponse(APIModel):
    csrf_token: str


class InvitationCreate(APIModel):
    email: EmailStr
    role_id: str | None = None


class InvitationRead(APIModel):
    id: str
    organization_id: str
    email: EmailStr
    role_id: str | None = None
    status: InvitationStatus
    expires_at: datetime
    created_at: datetime
    email_status: str | None = None
    email_outbox_id: str | None = None


class InvitationAccept(APIModel):
    token: str = Field(min_length=20, max_length=256)
    password: str | None = Field(default=None, min_length=10, max_length=256)
    full_name: str | None = Field(default=None, max_length=160)


class MembershipUpdate(APIModel):
    status: MembershipStatus


class RoleAssignment(APIModel):
    role_id: str


class PasswordResetRequest(APIModel):
    email: EmailStr


class PasswordResetConfirm(APIModel):
    token: str = Field(min_length=20, max_length=256)
    new_password: str = Field(min_length=10, max_length=256)


class EmailVerificationConfirm(APIModel):
    token: str = Field(min_length=20, max_length=256)


class MessageResponse(APIModel):
    message: str
    email_status: str | None = None
    email_outbox_id: str | None = None


class EmailDeliveryRead(APIModel):
    id: str
    template: str
    status: str
    attempts: int
    created_at: datetime
    sent_at: datetime | None = None
    failed_at: datetime | None = None
    delivery_failed: bool = False


class EmailOutboxRead(APIModel):
    id: str
    recipient_email: EmailStr
    template: str
    subject: str
    status: str
    attempts: int
    max_attempts: int
    next_attempt_at: datetime
    created_at: datetime
    sent_at: datetime | None = None
    failed_at: datetime | None = None
    last_error: str | None = None
    provider_message_id: str | None = None


class EmailOutboxStats(APIModel):
    pending: int = 0
    processing: int = 0
    sent: int = 0
    failed: int = 0
    total: int = 0


class MfaChallengeRequest(APIModel):
    mfa_token: str = Field(min_length=20, max_length=4096)
    code: str | None = Field(default=None, min_length=6, max_length=6)
    recovery_code: str | None = Field(default=None, min_length=4, max_length=64)


class MfaEnrollRequest(APIModel):
    password: str = Field(min_length=1, max_length=256)


class MfaEnrollResponse(APIModel):
    secret: str
    otpauth_uri: str


class MfaCodeRequest(APIModel):
    code: str = Field(min_length=6, max_length=6)


class MfaReauthRequest(APIModel):
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(min_length=6, max_length=6)
    recovery_code: str | None = Field(default=None, min_length=4, max_length=64)


class PasskeyRead(APIModel):
    id: str
    name: str
    transports: list[str] = Field(default_factory=list)
    created_at: datetime
    last_used_at: datetime | None = None


class PasskeyRegisterRequest(APIModel):
    password: str = Field(min_length=1, max_length=256)


class PasskeyRegistrationOptions(APIModel):
    challenge_id: str
    options: dict


class PasskeyRegistrationVerify(APIModel):
    challenge_id: str
    credential: dict
    name: str = Field(default="Passkey", min_length=1, max_length=120)


class PasskeyLoginOptionsRequest(APIModel):
    email: EmailStr
    organization_slug: str | None = Field(
        default=None, min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]*$"
    )


class PasskeyLoginOptions(APIModel):
    challenge_id: str
    options: dict
    organization_name: str


class PasskeyLoginVerify(APIModel):
    challenge_id: str
    credential: dict


class PasskeyDeleteRequest(APIModel):
    password: str = Field(min_length=1, max_length=256)


class StepUpRequest(APIModel):
    password: str = Field(min_length=1, max_length=256)
    code: str | None = Field(default=None, min_length=6, max_length=6)
    recovery_code: str | None = Field(default=None, min_length=4, max_length=64)


class StepUpResponse(APIModel):
    step_up_token: str
    expires_in: int


class MfaStatusResponse(APIModel):
    enabled: bool
    pending: bool
    enabled_at: datetime | None = None


class MfaRecoveryCodesResponse(APIModel):
    recovery_codes: list[str]
    message: str = "Store these recovery codes securely. They are shown once."
