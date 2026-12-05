"""Registration, login, refresh, logout, reset and organization switching."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.api.deps import DbSessionDep, PrincipalDep, SettingsDep
from app.core.errors import UnauthorizedError
from app.models.enums import MembershipStatus
from app.schemas.auth import (
    AuthResponse,
    CsrfResponse,
    EmailDeliveryRead,
    EmailVerificationConfirm,
    InvitationAccept,
    LoginRequest,
    MembershipRead,
    MeResponse,
    MessageResponse,
    MfaChallengeRequest,
    MfaChallengeResponse,
    MfaCodeRequest,
    MfaEnrollRequest,
    MfaEnrollResponse,
    MfaReauthRequest,
    MfaRecoveryCodesResponse,
    MfaStatusResponse,
    PasskeyDeleteRequest,
    PasskeyLoginOptions,
    PasskeyLoginOptionsRequest,
    PasskeyLoginVerify,
    PasskeyRead,
    PasskeyRegisterRequest,
    PasskeyRegistrationOptions,
    PasskeyRegistrationVerify,
    PasswordResetConfirm,
    PasswordResetRequest,
    RefreshResponse,
    RegisterRequest,
    SessionRead,
    StepUpRequest,
    StepUpResponse,
    SwitchOrganizationRequest,
)
from app.security.csrf import (
    clear_csrf_cookie,
    set_csrf_cookie,
    verify_csrf,
)
from app.security.request import client_ip, request_user_agent
from app.security.tokens import create_csrf_token
from app.services.auth import AuthService, IssuedAuth, MfaChallenge
from app.services.mfa import MfaService
from app.services.passkeys import PasskeyService
from app.services.permissions import USER_MANAGE

router = APIRouter(prefix="/auth", tags=["authentication"])


def _service(session, settings) -> AuthService:
    return AuthService(session, settings=settings)


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    return client_ip(request, request.app.state.settings), request_user_agent(request)


def _set_session_cookies(response: Response, issued: IssuedAuth, settings) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=issued.refresh_token,
        max_age=settings.refresh_token_ttl_days * 24 * 60 * 60,
        httponly=True,
        secure=settings.cookie_secure or settings.is_production,
        samesite=settings.cookie_samesite,
        domain=settings.cookie_domain,
        path="/api/v1/auth",
    )
    set_csrf_cookie(response, issued.csrf_token, settings)


def _clear_session_cookies(response: Response, settings) -> None:
    response.delete_cookie(
        settings.refresh_cookie_name,
        path="/api/v1/auth",
        domain=settings.cookie_domain,
    )
    clear_csrf_cookie(response, settings)


def _auth_response(issued: IssuedAuth, settings) -> AuthResponse:
    return AuthResponse(
        access_token=issued.access_token,
        expires_in=settings.access_token_ttl_minutes * 60,
        csrf_token=issued.csrf_token,
        session_id=issued.session.id,
        user=issued.user,
        organization=issued.organization,
        memberships=issued.memberships,
        roles=issued.roles,
        permissions=issued.permissions,
        email_status=issued.email_status,
        email_outbox_id=issued.email_outbox_id,
        mfa_enabled=issued.mfa_enabled,
        mfa_enrollment_required=issued.mfa_enrollment_required,
    )


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register an organization and its owner",
)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AuthResponse:
    ip, agent = _request_meta(request)
    issued = await _service(session, settings).register(
        payload, ip_address=ip, user_agent=agent
    )
    _set_session_cookies(response, issued, settings)
    return _auth_response(issued, settings)


@router.post(
    "/login",
    response_model=AuthResponse | MfaChallengeResponse,
    summary="Sign in",
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AuthResponse | MfaChallengeResponse:
    ip, agent = _request_meta(request)
    issued = await _service(session, settings).login(
        email=payload.email,
        password=payload.password,
        organization_slug=payload.organization_slug,
        ip_address=ip,
        user_agent=agent,
    )
    if isinstance(issued, MfaChallenge):
        return MfaChallengeResponse(
            mfa_token=issued.mfa_token,
            expires_in=issued.expires_in,
            user=issued.user,
            organization=issued.organization,
            mfa_enrollment_required=issued.mfa_enrollment_required,
        )
    _set_session_cookies(response, issued, settings)
    return _auth_response(issued, settings)


@router.post("/refresh", response_model=RefreshResponse, summary="Rotate the refresh token")
async def refresh(
    request: Request,
    response: Response,
    session: DbSessionDep,
    settings: SettingsDep,
) -> RefreshResponse:
    verify_csrf(request, settings)
    raw = request.cookies.get(settings.refresh_cookie_name)
    if not raw:
        raise UnauthorizedError("A refresh session is required.")
    ip, agent = _request_meta(request)
    issued = await _service(session, settings).refresh(
        raw, ip_address=ip, user_agent=agent
    )
    _set_session_cookies(response, issued, settings)
    return RefreshResponse(
        access_token=issued.access_token,
        expires_in=settings.access_token_ttl_minutes * 60,
        csrf_token=issued.csrf_token,
        session_id=issued.session.id,
        user=issued.user,
        organization=issued.organization,
        memberships=issued.memberships,
        roles=issued.roles,
        permissions=issued.permissions,
        email_status=issued.email_status,
        email_outbox_id=issued.email_outbox_id,
        mfa_enabled=issued.mfa_enabled,
        mfa_enrollment_required=issued.mfa_enrollment_required,
    )


@router.post("/logout", response_model=MessageResponse, summary="Revoke the current session")
async def logout(
    request: Request,
    response: Response,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MessageResponse:
    verify_csrf(request, settings)
    ip, agent = _request_meta(request)
    await _service(session, settings).logout(
        refresh_token=request.cookies.get(settings.refresh_cookie_name),
        payload=principal_to_payload(principal, request),
        ip_address=ip,
        user_agent=agent,
    )
    _clear_session_cookies(response, settings)
    return MessageResponse(message="Signed out.")


@router.post(
    "/logout-all", response_model=MessageResponse, summary="Revoke every session for this user"
)
async def logout_all(
    request: Request,
    response: Response,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MessageResponse:
    ip, agent = _request_meta(request)
    await _service(session, settings).logout_all(
        user_id=principal.user_id,
        organization_id=principal.organization_id,
        ip_address=ip,
        user_agent=agent,
    )
    _clear_session_cookies(response, settings)
    return MessageResponse(message="Signed out from all devices.")


@router.get("/me", response_model=MeResponse, summary="Current principal and memberships")
async def me(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    request: Request,
) -> MeResponse:
    return await _service(session, settings).me(principal_to_payload(principal, request))


@router.post(
    "/mfa/verify",
    response_model=AuthResponse,
    summary="Complete an MFA challenge",
)
async def verify_mfa(
    payload: MfaChallengeRequest,
    request: Request,
    response: Response,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AuthResponse:
    ip, agent = _request_meta(request)
    issued = await _service(session, settings).complete_mfa(
        mfa_token=payload.mfa_token,
        code=payload.code,
        recovery_code=payload.recovery_code,
        ip_address=ip,
        user_agent=agent,
    )
    _set_session_cookies(response, issued, settings)
    return _auth_response(issued, settings)


@router.get(
    "/mfa/status",
    response_model=MfaStatusResponse,
    summary="Read MFA status for the current user",
)
async def mfa_status(
    principal: PrincipalDep, session: DbSessionDep, settings: SettingsDep
) -> MfaStatusResponse:
    from app.repositories.user import UserRepository

    user = await UserRepository(session).get_global(principal.user_id)
    if user is None:
        raise UnauthorizedError("The session principal no longer exists.")
    result = await MfaService(session, settings=settings).status(user=user)
    return MfaStatusResponse(**result)


@router.post(
    "/mfa/enroll",
    response_model=MfaEnrollResponse,
    summary="Start TOTP enrollment",
)
async def enroll_mfa(
    payload: MfaEnrollRequest,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MfaEnrollResponse:
    from app.repositories.user import UserRepository

    ip, agent = _request_meta(request)
    user = await UserRepository(session).get_global(principal.user_id)
    if user is None:
        raise UnauthorizedError("The session principal no longer exists.")
    secret, uri = await MfaService(session, settings=settings).enroll(
        user=user, password=payload.password, ip_address=ip, user_agent=agent
    )
    return MfaEnrollResponse(secret=secret, otpauth_uri=uri)


@router.post(
    "/mfa/activate",
    response_model=MfaRecoveryCodesResponse,
    summary="Activate TOTP and return one-time recovery codes",
)
async def activate_mfa(
    payload: MfaCodeRequest,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MfaRecoveryCodesResponse:
    from app.repositories.user import UserRepository

    ip, agent = _request_meta(request)
    user = await UserRepository(session).get_global(principal.user_id)
    if user is None:
        raise UnauthorizedError("The session principal no longer exists.")
    codes = await MfaService(session, settings=settings).activate(
        user=user,
        code=payload.code,
        current_session_id=principal.session_id,
        ip_address=ip,
        user_agent=agent,
    )
    return MfaRecoveryCodesResponse(recovery_codes=codes)


@router.post(
    "/mfa/disable",
    response_model=MessageResponse,
    summary="Disable MFA after reauthentication",
)
async def disable_mfa(
    payload: MfaReauthRequest,
    request: Request,
    response: Response,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MessageResponse:
    from app.repositories.user import UserRepository

    ip, agent = _request_meta(request)
    user = await UserRepository(session).get_global(principal.user_id)
    if user is None:
        raise UnauthorizedError("The session principal no longer exists.")
    await MfaService(session, settings=settings).disable(
        user=user,
        password=payload.password,
        code=payload.code,
        recovery_code=payload.recovery_code,
        ip_address=ip,
        user_agent=agent,
    )
    _clear_session_cookies(response, settings)
    return MessageResponse(message="MFA disabled. Sign in again.")


@router.post(
    "/mfa/recovery-codes/regenerate",
    response_model=MfaRecoveryCodesResponse,
    summary="Regenerate one-time recovery codes",
)
async def regenerate_recovery_codes(
    payload: MfaReauthRequest,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MfaRecoveryCodesResponse:
    from app.repositories.user import UserRepository

    ip, agent = _request_meta(request)
    user = await UserRepository(session).get_global(principal.user_id)
    if user is None:
        raise UnauthorizedError("The session principal no longer exists.")
    codes = await MfaService(session, settings=settings).regenerate_recovery_codes(
        user=user,
        password=payload.password,
        code=payload.code,
        recovery_code=payload.recovery_code,
        ip_address=ip,
        user_agent=agent,
    )
    return MfaRecoveryCodesResponse(recovery_codes=codes)


@router.get(
    "/email-delivery/{outbox_id}",
    response_model=EmailDeliveryRead,
    summary="Read transactional email delivery status",
)
async def email_delivery_status(
    outbox_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> EmailDeliveryRead:
    outbox = await _service(session, settings).email.get_status(outbox_id)
    allowed = outbox is not None and (
        outbox.user_id == principal.user_id
        or (
            outbox.organization_id == principal.organization_id
            and principal.has_permission(USER_MANAGE)
        )
    )
    if not allowed:
        from app.core.errors import NotFoundError

        raise NotFoundError("The email delivery record was not found.")
    return EmailDeliveryRead(
        id=outbox.id,
        template=outbox.template,
        status=outbox.status.value,
        attempts=outbox.attempts,
        created_at=outbox.created_at,
        sent_at=outbox.sent_at,
        failed_at=outbox.failed_at,
        delivery_failed=outbox.status.value == "failed",
    )


@router.get(
    "/organizations",
    response_model=list[MembershipRead],
    summary="Organizations available to the current user",
)
async def organizations(
    principal: PrincipalDep, session: DbSessionDep, settings: SettingsDep
) -> list[MembershipRead]:
    memberships = await _service(session, settings).list_memberships(
        user_id=principal.user_id
    )
    return [item for item in memberships if item.status == MembershipStatus.ACTIVE]


@router.post(
    "/step-up",
    response_model=StepUpResponse,
    summary="Re-authenticate for a sensitive action",
)
async def step_up(
    payload: StepUpRequest,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> StepUpResponse:
    from app.repositories.user import UserRepository

    ip, agent = _request_meta(request)
    user = await UserRepository(session).get_global(principal.user_id)
    if user is None:
        raise UnauthorizedError("The session principal no longer exists.")
    token = await _service(session, settings).step_up(
        user=user,
        password=payload.password,
        code=payload.code,
        recovery_code=payload.recovery_code,
        session_id=principal.session_id or "",
        ip_address=ip,
        user_agent=agent,
    )
    return StepUpResponse(
        step_up_token=token,
        expires_in=settings.step_up_ttl_minutes * 60,
    )


@router.get(
    "/passkeys",
    response_model=list[PasskeyRead],
    summary="List the current user's passkeys",
)
async def list_passkeys(
    principal: PrincipalDep, session: DbSessionDep, settings: SettingsDep
) -> list[PasskeyRead]:
    return await PasskeyService(session, settings=settings).list_credentials(
        user_id=principal.user_id
    )


@router.post(
    "/passkeys/register/options",
    response_model=PasskeyRegistrationOptions,
    summary="Start passkey registration",
)
async def passkey_registration_options(
    payload: PasskeyRegisterRequest,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> PasskeyRegistrationOptions:
    from app.repositories.user import UserRepository

    ip, agent = _request_meta(request)
    user = await UserRepository(session).get_global(principal.user_id)
    if user is None:
        raise UnauthorizedError("The session principal no longer exists.")
    challenge_id, options = await PasskeyService(
        session, settings=settings
    ).begin_registration(
        user=user, password=payload.password, ip_address=ip, user_agent=agent
    )
    return PasskeyRegistrationOptions(challenge_id=challenge_id, options=options)


@router.post(
    "/passkeys/register/verify",
    response_model=PasskeyRead,
    status_code=status.HTTP_201_CREATED,
    summary="Finish passkey registration",
)
async def passkey_registration_verify(
    payload: PasskeyRegistrationVerify,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> PasskeyRead:
    from app.repositories.user import UserRepository

    ip, agent = _request_meta(request)
    user = await UserRepository(session).get_global(principal.user_id)
    if user is None:
        raise UnauthorizedError("The session principal no longer exists.")
    return await PasskeyService(session, settings=settings).finish_registration(
        user=user,
        challenge_id=payload.challenge_id,
        credential=payload.credential,
        name=payload.name,
        ip_address=ip,
        user_agent=agent,
    )


@router.delete(
    "/passkeys/{passkey_id}",
    response_model=MessageResponse,
    summary="Delete a passkey after password re-authentication",
)
async def delete_passkey(
    passkey_id: str,
    payload: PasskeyDeleteRequest,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MessageResponse:
    from app.repositories.user import UserRepository

    ip, agent = _request_meta(request)
    user = await UserRepository(session).get_global(principal.user_id)
    if user is None:
        raise UnauthorizedError("The session principal no longer exists.")
    await PasskeyService(session, settings=settings).delete_credential(
        user=user,
        credential_id=passkey_id,
        password=payload.password,
        ip_address=ip,
        user_agent=agent,
    )
    return MessageResponse(message="Passkey removed.")


@router.post(
    "/passkeys/login/options",
    response_model=PasskeyLoginOptions,
    summary="Start passwordless passkey sign-in",
)
async def passkey_login_options(
    payload: PasskeyLoginOptionsRequest,
    request: Request,
    session: DbSessionDep,
    settings: SettingsDep,
) -> PasskeyLoginOptions:
    ip, _ = _request_meta(request)
    challenge_id, options, organization_name = await PasskeyService(
        session, settings=settings
    ).begin_authentication(
        email=payload.email,
        organization_slug=payload.organization_slug,
        ip_address=ip,
    )
    return PasskeyLoginOptions(
        challenge_id=challenge_id,
        options=options,
        organization_name=organization_name,
    )


@router.post(
    "/passkeys/login/verify",
    response_model=AuthResponse,
    summary="Finish passwordless passkey sign-in",
)
async def passkey_login_verify(
    payload: PasskeyLoginVerify,
    request: Request,
    response: Response,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AuthResponse:
    ip, agent = _request_meta(request)
    issued = await PasskeyService(session, settings=settings).finish_authentication(
        challenge_id=payload.challenge_id,
        credential=payload.credential,
        ip_address=ip,
        user_agent=agent,
    )
    _set_session_cookies(response, issued, settings)
    return _auth_response(issued, settings)


@router.get("/sessions", response_model=list[SessionRead], summary="Active sessions")
async def sessions(
    principal: PrincipalDep, session: DbSessionDep, settings: SettingsDep
) -> list[SessionRead]:
    return await _service(session, settings).list_sessions(user_id=principal.user_id)


@router.delete(
    "/sessions/{session_id}",
    response_model=MessageResponse,
    summary="Revoke one of the current user's sessions",
)
async def revoke_session(
    session_id: str,
    request: Request,
    response: Response,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MessageResponse:
    ip, agent = _request_meta(request)
    was_current = await _service(session, settings).revoke_session(
        user_id=principal.user_id,
        session_id=session_id,
        current_session_id=principal.session_id,
        ip_address=ip,
        user_agent=agent,
    )
    if was_current:
        _clear_session_cookies(response, settings)
    return MessageResponse(message="Session revoked.")


@router.post(
    "/switch-organization",
    response_model=AuthResponse,
    summary="Switch the active organization",
)
async def switch_organization(
    payload: SwitchOrganizationRequest,
    request: Request,
    response: Response,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AuthResponse:
    ip, agent = _request_meta(request)
    issued = await _service(session, settings).switch_organization(
        user_id=principal.user_id,
        target_organization_id=payload.organization_id,
        current_session_id=principal.session_id or "",
        ip_address=ip,
        user_agent=agent,
    )
    _set_session_cookies(response, issued, settings)
    return _auth_response(issued, settings)


@router.get("/csrf", response_model=CsrfResponse, summary="Issue a CSRF token")
async def csrf(response: Response, settings: SettingsDep) -> CsrfResponse:
    token = create_csrf_token()
    set_csrf_cookie(response, token, settings)
    return CsrfResponse(csrf_token=token)


@router.post(
    "/password-reset/request",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request a password reset",
)
async def request_password_reset(
    payload: PasswordResetRequest,
    request: Request,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MessageResponse:
    ip, _ = _request_meta(request)
    await _service(session, settings).request_password_reset(
        email=payload.email, ip_address=ip
    )
    return MessageResponse(
        message="If the account exists, a password reset message has been queued.",
        email_status="queued",
    )


@router.post(
    "/password-reset/confirm",
    response_model=MessageResponse,
    summary="Complete a password reset",
)
async def confirm_password_reset(
    payload: PasswordResetConfirm,
    request: Request,
    response: Response,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MessageResponse:
    ip, agent = _request_meta(request)
    await _service(session, settings).confirm_password_reset(
        token=payload.token,
        new_password=payload.new_password,
        ip_address=ip,
        user_agent=agent,
    )
    _clear_session_cookies(response, settings)
    return MessageResponse(message="Password updated. Sign in again.")


@router.post(
    "/email-verification/request",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request an email verification message",
)
async def request_email_verification(
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MessageResponse:
    ip, _ = _request_meta(request)
    from app.repositories.user import UserRepository

    user = await UserRepository(session).get_global(principal.user_id)
    if user is not None:
        await _service(session, settings).request_email_verification(
            user=user, ip_address=ip
        )
    return MessageResponse(
        message="If the account exists, a verification message has been queued.",
        email_status="queued",
    )


@router.post(
    "/email-verification/confirm",
    response_model=MessageResponse,
    summary="Confirm an email address",
)
async def confirm_email_verification(
    payload: EmailVerificationConfirm,
    request: Request,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MessageResponse:
    ip, agent = _request_meta(request)
    await _service(session, settings).confirm_email_verification(
        token=payload.token, ip_address=ip, user_agent=agent
    )
    return MessageResponse(message="Email verified.")


@router.post(
    "/invitations/accept",
    response_model=AuthResponse,
    summary="Accept an organization invitation",
)
async def accept_invitation(
    payload: InvitationAccept,
    request: Request,
    response: Response,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AuthResponse:
    ip, agent = _request_meta(request)
    issued = await _service(session, settings).accept_invitation(
        payload=payload, ip_address=ip, user_agent=agent
    )
    _set_session_cookies(response, issued, settings)
    return _auth_response(issued, settings)


def principal_to_payload(principal, request: Request):
    """Build a verified token payload view without re-decoding the header."""
    from app.security.tokens import TokenPayload

    del request
    return TokenPayload(
        sub=principal.user_id,
        org=principal.organization_id,
        roles=list(principal.roles),
        iss="verified-session",
        aud="verified-session",
        iat=0,
        exp=principal.token_exp or 0,
        jti=principal.token_jti or "",
        sid=principal.session_id,
    )
