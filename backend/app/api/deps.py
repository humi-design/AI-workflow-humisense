"""Shared FastAPI dependencies.

Dependencies only read from ``request.app.state``. No identity or tenant is
ever taken from client-supplied headers.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base import ConnectorRegistry
from app.core.config import Settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.database.session import Database
from app.models.enums import AuthSessionStatus, MembershipStatus
from app.repositories.auth import AuthSessionRepository, RevokedAccessTokenRepository
from app.repositories.base import utcnow
from app.repositories.identity import PermissionRepository, UserRoleRepository
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.security import UserMfaRepository
from app.repositories.user import UserRepository
from app.security import Principal, decode_access_token
from app.security.tokens import decode_step_up_token
from app.services.system import SystemService


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_database(request: Request) -> Database:
    return request.app.state.database


def get_system_service(request: Request) -> SystemService:
    return request.app.state.system_service


def get_connector_registry(request: Request) -> ConnectorRegistry:
    return request.app.state.connector_registry


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    database: Database = request.app.state.database
    async for session in database.session():
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        else:
            await session.commit()


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
DatabaseDep = Annotated[Database, Depends(get_database)]
SystemServiceDep = Annotated[SystemService, Depends(get_system_service)]
ConnectorRegistryDep = Annotated[ConnectorRegistry, Depends(get_connector_registry)]
DbSessionDep = Annotated[AsyncSession, Depends(get_db_session)]


_bearer_scheme = HTTPBearer(auto_error=False)


async def get_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    settings: SettingsDep,
    session: DbSessionDep,
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("A bearer access token is required.")
    payload = decode_access_token(credentials.credentials, settings)
    if not payload.sid:
        raise UnauthorizedError("The access token is not bound to a session.")
    if await RevokedAccessTokenRepository(session).is_revoked(payload.jti):
        raise UnauthorizedError("The access token has been revoked.")

    auth_session = await AuthSessionRepository(session).get_by_id(payload.sid)
    if (
        auth_session is None
        or auth_session.status != AuthSessionStatus.ACTIVE
        or auth_session.expires_at <= utcnow()
        or auth_session.user_id != payload.sub
        or auth_session.organization_id != payload.org
    ):
        raise UnauthorizedError("The session is invalid, expired or revoked.")

    user = await UserRepository(session).get_global(payload.sub)
    if user is None or not user.is_active:
        raise UnauthorizedError("The account is not active.")
    organization = await OrganizationRepository(session).get_by_id(payload.org)
    if organization is None or not organization.is_active:
        raise ForbiddenError("The organization is not active.")
    membership = await MembershipRepository(session).get_by_org_user(
        organization_id=payload.org, user_id=payload.sub
    )
    if membership is None:
        raise ForbiddenError("You are not a member of this organization.")
    if membership.status != MembershipStatus.ACTIVE:
        raise ForbiddenError("Your organization membership is not active.")

    if organization.mfa_required:
        credential = await UserMfaRepository(session).get_for_user(user.id)
        if credential is None or not credential.enabled:
            path = request.url.path
            enrollment_allowed = (
                path.startswith("/api/v1/auth/mfa")
                or path
                in {
                    "/api/v1/auth/me",
                    "/api/v1/auth/logout",
                    "/api/v1/auth/logout-all",
                }
                or (path == "/api/v1/organizations/current" and request.method == "GET")
            )
            if not enrollment_allowed:
                raise ForbiddenError(
                    "Two-step verification enrollment is required before using the application."
                )

    roles = await UserRoleRepository(session).list_roles_for_user(
        organization_id=payload.org, user_id=payload.sub
    )
    permissions = await PermissionRepository(session).codes_for_user(
        organization_id=payload.org, user_id=payload.sub
    )
    return Principal(
        user_id=payload.sub,
        organization_id=payload.org,
        roles=tuple(role.slug for role in roles),
        permissions=tuple(sorted(permissions)),
        session_id=payload.sid,
        membership_id=membership.id,
        token_jti=payload.jti,
        token_exp=payload.exp,
        is_platform_admin=bool(user.is_superuser),
    )


def require_admin(principal: PrincipalDep) -> Principal:
    if not principal.has_role("admin"):
        raise ForbiddenError("Administrator privileges are required.")
    return principal


def require_superadmin(principal: PrincipalDep) -> Principal:
    if not principal.has_role("superadmin"):
        raise ForbiddenError("Platform administrator privileges are required.")
    return principal


def require_permission(permission: str):
    def dependency(principal: PrincipalDep) -> Principal:
        if not principal.has_permission(permission):
            raise ForbiddenError("You do not have permission for this action.")
        return principal

    return dependency


PrincipalDep = Annotated[Principal, Depends(get_principal)]
AdminPrincipalDep = Annotated[Principal, Depends(require_admin)]
SuperAdminPrincipalDep = Annotated[Principal, Depends(require_superadmin)]


def require_platform_admin(principal: PrincipalDep) -> Principal:
    if not principal.is_platform_admin:
        raise ForbiddenError("Platform administrator privileges are required.")
    return principal


PlatformAdminDep = Annotated[Principal, Depends(require_platform_admin)]


async def require_step_up(
    request: Request, principal: PrincipalDep, settings: SettingsDep
) -> Principal:
    token = request.headers.get("X-Step-Up-Token")
    if not token:
        raise ForbiddenError("Recent re-authentication is required for this action.")
    payload = decode_step_up_token(token, settings)
    if (
        payload.sub != principal.user_id
        or payload.org != principal.organization_id
        or payload.sid != principal.session_id
    ):
        raise ForbiddenError("The step-up token does not match this session.")
    return principal


StepUpDep = Annotated[Principal, Depends(require_step_up)]
