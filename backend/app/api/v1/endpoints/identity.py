"""Role and permission routes (administration)."""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.deps import DbSessionDep, PrincipalDep
from app.schemas.identity import (
    PermissionCreate,
    PermissionRead,
    RoleAssignmentCreate,
    RoleCreate,
    RoleRead,
    UserRoleRead,
)
from app.services.identity import IdentityService

router = APIRouter(tags=["identity"])


@router.get(
    "/permissions", response_model=list[PermissionRead], summary="List permissions"
)
async def list_permissions(
    principal: PrincipalDep, session: DbSessionDep
) -> list[PermissionRead]:
    permissions = await IdentityService(session).list_permissions()
    return [PermissionRead.model_validate(item) for item in permissions]


@router.post(
    "/permissions",
    response_model=PermissionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a permission (platform admin)",
)
async def create_permission(
    payload: PermissionCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> PermissionRead:
    permission = await IdentityService(session).create_permission(
        payload, actor_user_id=principal.user_id
    )
    return PermissionRead.model_validate(permission)


@router.get("/roles", response_model=list[RoleRead], summary="List roles")
async def list_roles(principal: PrincipalDep, session: DbSessionDep) -> list[RoleRead]:
    roles = await IdentityService(session).list_roles(
        organization_id=principal.organization_id
    )
    return [RoleRead.model_validate(item) for item in roles]


@router.post(
    "/roles",
    response_model=RoleRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a role (admin)",
)
async def create_role(
    payload: RoleCreate, principal: PrincipalDep, session: DbSessionDep
) -> RoleRead:
    role = await IdentityService(session).create_role(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
        actor_permissions=set(principal.permissions),
    )
    return RoleRead.model_validate(role)


@router.post(
    "/users/{user_id}/roles",
    response_model=UserRoleRead,
    status_code=status.HTTP_201_CREATED,
    summary="Assign a role to a user (admin)",
)
async def assign_role(
    user_id: str,
    payload: RoleAssignmentCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> UserRoleRead:
    assignment = await IdentityService(session).assign_role(
        organization_id=principal.organization_id,
        user_id=user_id,
        role_id=payload.role_id,
        actor_user_id=principal.user_id,
    )
    return UserRoleRead.model_validate(assignment)


@router.get(
    "/users/{user_id}/roles",
    response_model=list[RoleRead],
    summary="List roles assigned to a user",
)
async def list_user_roles(
    user_id: str, principal: PrincipalDep, session: DbSessionDep
) -> list[RoleRead]:
    roles = await IdentityService(session).list_user_roles(
        organization_id=principal.organization_id, user_id=user_id
    )
    return [RoleRead.model_validate(item) for item in roles]
