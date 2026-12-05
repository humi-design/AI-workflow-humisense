"""Organization profile, membership and invitation administration."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.deps import (
    DbSessionDep,
    PrincipalDep,
    SettingsDep,
    require_permission,
    require_step_up,
)
from app.models.enums import EmailOutboxStatus, MembershipStatus
from app.schemas.auth import (
    EmailOutboxRead,
    EmailOutboxStats,
    InvitationCreate,
    InvitationRead,
    MembershipRead,
    MembershipUpdate,
    OrganizationEmailSettingsUpdate,
    OrganizationRead,
    OrganizationUpdate,
    RoleAssignment,
)
from app.security.request import client_ip, request_user_agent
from app.services.auth import AuthService
from app.services.email import EmailService
from app.services.mfa import MfaService
from app.services.permissions import (
    ORGANIZATION_MANAGE,
    ORGANIZATION_READ,
    ROLE_MANAGE,
    USER_MANAGE,
)

router = APIRouter(prefix="/organizations", tags=["organizations"])


def _service(session, settings) -> AuthService:
    return AuthService(session, settings=settings)


def _meta(request: Request) -> tuple[str | None, str | None]:
    return client_ip(request, request.app.state.settings), request_user_agent(request)


@router.get(
    "/current",
    response_model=OrganizationRead,
    summary="Read the current organization",
    dependencies=[Depends(require_permission(ORGANIZATION_READ))],
)
async def current_organization(
    principal: PrincipalDep, session: DbSessionDep, settings: SettingsDep
) -> OrganizationRead:
    organization = await _service(session, settings).organizations.get_by_id(
        principal.organization_id
    )
    if organization is None:
        from app.core.errors import NotFoundError

        raise NotFoundError("The organization was not found.")
    return OrganizationRead.model_validate(organization)


@router.patch(
    "/current",
    response_model=OrganizationRead,
    summary="Update the current organization",
    dependencies=[Depends(require_permission(ORGANIZATION_MANAGE))],
)
async def update_current_organization(
    payload: OrganizationUpdate,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> OrganizationRead:
    ip, agent = _meta(request)
    organization = await _service(session, settings).update_organization(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
        ip_address=ip,
        user_agent=agent,
    )
    return OrganizationRead.model_validate(organization)


@router.put(
    "/current/email",
    response_model=OrganizationRead,
    summary="Update tenant SMTP and sender settings",
    dependencies=[
        Depends(require_permission(ORGANIZATION_MANAGE)),
        Depends(require_step_up),
    ],
)
async def update_email_settings(
    payload: OrganizationEmailSettingsUpdate,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> OrganizationRead:
    ip, agent = _meta(request)
    organization = await _service(session, settings).update_email_settings(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
        ip_address=ip,
        user_agent=agent,
    )
    return OrganizationRead.model_validate(organization)


@router.get(
    "/current/email/outbox",
    response_model=list[EmailOutboxRead],
    summary="List transactional email outbox records",
    dependencies=[Depends(require_permission(ORGANIZATION_MANAGE))],
)
async def list_email_outbox(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    status_filter: EmailOutboxStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[EmailOutboxRead]:
    rows = await EmailService(session, settings=settings).list_for_organization(
        organization_id=principal.organization_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return [EmailOutboxRead.model_validate(row) for row in rows]


@router.get(
    "/current/email/stats",
    response_model=EmailOutboxStats,
    summary="Summarize transactional email delivery",
    dependencies=[Depends(require_permission(ORGANIZATION_MANAGE))],
)
async def email_outbox_stats(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> EmailOutboxStats:
    return EmailOutboxStats(
        **await EmailService(session, settings=settings).stats_for_organization(
            organization_id=principal.organization_id
        )
    )


@router.post(
    "/current/email/outbox/{outbox_id}/retry",
    response_model=EmailOutboxRead,
    summary="Retry a failed or stuck email delivery",
    dependencies=[Depends(require_permission(ORGANIZATION_MANAGE))],
)
async def retry_email_outbox(
    outbox_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> EmailOutboxRead:
    from app.core.errors import NotFoundError

    row = await EmailService(session, settings=settings).retry_for_organization(
        organization_id=principal.organization_id, outbox_id=outbox_id
    )
    if row is None:
        raise NotFoundError("The email delivery record was not found.")
    return EmailOutboxRead.model_validate(row)


@router.get(
    "/current/members",
    response_model=list[MembershipRead],
    summary="List organization members",
    dependencies=[Depends(require_permission(USER_MANAGE))],
)
async def list_members(
    principal: PrincipalDep, session: DbSessionDep, settings: SettingsDep
) -> list[MembershipRead]:
    return await _service(session, settings).list_organization_members(
        organization_id=principal.organization_id
    )


@router.patch(
    "/current/members/{membership_id}",
    response_model=MembershipRead,
    summary="Activate, suspend or revoke a membership",
    dependencies=[Depends(require_permission(USER_MANAGE))],
)
async def update_member(
    membership_id: str,
    payload: MembershipUpdate,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MembershipRead:
    ip, agent = _meta(request)
    return await _service(session, settings).update_membership(
        organization_id=principal.organization_id,
        membership_id=membership_id,
        payload=payload,
        actor_user_id=principal.user_id,
        ip_address=ip,
        user_agent=agent,
    )


@router.delete(
    "/current/members/{membership_id}",
    response_model=MembershipRead,
    summary="Remove a member from the organization",
    dependencies=[Depends(require_permission(USER_MANAGE))],
)
async def remove_member(
    membership_id: str,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MembershipRead:
    ip, agent = _meta(request)
    return await _service(session, settings).update_membership(
        organization_id=principal.organization_id,
        membership_id=membership_id,
        payload=MembershipUpdate(status=MembershipStatus.REVOKED),
        actor_user_id=principal.user_id,
        ip_address=ip,
        user_agent=agent,
    )


@router.get(
    "/current/members/{membership_id}/permissions",
    response_model=list[str],
    summary="Read a member's effective permissions",
    dependencies=[Depends(require_permission(USER_MANAGE))],
)
async def member_permissions(
    membership_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> list[str]:
    return await _service(session, settings).member_permissions(
        organization_id=principal.organization_id,
        membership_id=membership_id,
    )


@router.post(
    "/current/members/{membership_id}/unlock",
    response_model=MembershipRead,
    summary="Unlock a member after failed login attempts",
    dependencies=[Depends(require_permission(USER_MANAGE))],
)
async def unlock_member(
    membership_id: str,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MembershipRead:
    ip, agent = _meta(request)
    return await _service(session, settings).unlock_member(
        organization_id=principal.organization_id,
        membership_id=membership_id,
        actor_user_id=principal.user_id,
        ip_address=ip,
        user_agent=agent,
    )


@router.post(
    "/current/members/{membership_id}/mfa-reset",
    response_model=MembershipRead,
    summary="Reset a member's MFA after an authorized recovery procedure",
    dependencies=[Depends(require_permission(USER_MANAGE))],
)
async def reset_member_mfa(
    membership_id: str,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MembershipRead:
    ip, agent = _meta(request)
    membership = await _service(session, settings).memberships.get(
        organization_id=principal.organization_id, entity_id=membership_id
    )
    if membership is None:
        from app.core.errors import NotFoundError

        raise NotFoundError("The membership was not found.")
    await MfaService(session, settings=settings).reset_for_member(
        organization_id=principal.organization_id,
        target_user_id=membership.user_id,
        actor_user_id=principal.user_id,
        ip_address=ip,
        user_agent=agent,
    )
    return await _service(session, settings)._membership_read(membership)


@router.post(
    "/current/members/{membership_id}/roles",
    response_model=MembershipRead,
    status_code=status.HTTP_201_CREATED,
    summary="Assign a role to a membership",
    dependencies=[Depends(require_permission(USER_MANAGE))],
)
async def assign_member_role(
    membership_id: str,
    payload: RoleAssignment,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MembershipRead:
    return await _service(session, settings).assign_membership_role(
        organization_id=principal.organization_id,
        membership_id=membership_id,
        role_id=payload.role_id,
        actor_user_id=principal.user_id,
    )


@router.delete(
    "/current/members/{membership_id}/roles/{role_id}",
    response_model=MembershipRead,
    summary="Remove a role from a membership",
    dependencies=[Depends(require_permission(ROLE_MANAGE))],
)
async def remove_member_role(
    membership_id: str,
    role_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MembershipRead:
    return await _service(session, settings).remove_membership_role(
        organization_id=principal.organization_id,
        membership_id=membership_id,
        role_id=role_id,
        actor_user_id=principal.user_id,
    )


@router.post(
    "/current/invitations",
    response_model=InvitationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Invite a user to the organization",
    dependencies=[Depends(require_permission(USER_MANAGE))],
)
async def create_invitation(
    payload: InvitationCreate,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> InvitationRead:
    ip, agent = _meta(request)
    invitation, _raw_token = await _service(session, settings).invite_member(
        organization_id=principal.organization_id,
        payload=payload,
        invited_by_user_id=principal.user_id,
        ip_address=ip,
        user_agent=agent,
    )
    return invitation


@router.get(
    "/current/invitations",
    response_model=list[InvitationRead],
    summary="List organization invitations",
    dependencies=[Depends(require_permission(USER_MANAGE))],
)
async def list_invitations(
    principal: PrincipalDep, session: DbSessionDep, settings: SettingsDep
) -> list[InvitationRead]:
    return await _service(session, settings).list_invitations(
        organization_id=principal.organization_id
    )


@router.post(
    "/current/invitations/{invitation_id}/resend",
    response_model=InvitationRead,
    summary="Resend a pending invitation with a fresh one-time token",
    dependencies=[Depends(require_permission(USER_MANAGE))],
)
async def resend_invitation(
    invitation_id: str,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> InvitationRead:
    ip, agent = _meta(request)
    return await _service(session, settings).resend_invitation(
        organization_id=principal.organization_id,
        invitation_id=invitation_id,
        actor_user_id=principal.user_id,
        ip_address=ip,
        user_agent=agent,
    )


@router.post(
    "/current/invitations/{invitation_id}/revoke",
    response_model=InvitationRead,
    summary="Revoke a pending invitation",
    dependencies=[Depends(require_permission(USER_MANAGE))],
)
async def revoke_invitation(
    invitation_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> InvitationRead:
    return await _service(session, settings).revoke_invitation(
        organization_id=principal.organization_id,
        invitation_id=invitation_id,
        actor_user_id=principal.user_id,
    )
