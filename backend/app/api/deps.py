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
from app.security import Principal, decode_access_token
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


def get_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    settings: SettingsDep,
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("A bearer access token is required.")
    payload = decode_access_token(credentials.credentials, settings)
    return Principal(
        user_id=payload.sub,
        organization_id=payload.org,
        roles=tuple(payload.roles),
    )


def require_admin(principal: PrincipalDep) -> Principal:
    if not principal.has_role("admin"):
        raise ForbiddenError("Administrator privileges are required.")
    return principal


def require_superadmin(principal: PrincipalDep) -> Principal:
    if not principal.has_role("superadmin"):
        raise ForbiddenError("Platform administrator privileges are required.")
    return principal


PrincipalDep = Annotated[Principal, Depends(get_principal)]
AdminPrincipalDep = Annotated[Principal, Depends(require_admin)]
SuperAdminPrincipalDep = Annotated[Principal, Depends(require_superadmin)]
