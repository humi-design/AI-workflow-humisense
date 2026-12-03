"""Role and permission service."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError
from app.models.identity import Permission, Role, UserRole
from app.repositories.identity import (
    PermissionRepository,
    RoleRepository,
    UserRoleRepository,
)
from app.schemas.identity import PermissionCreate, RoleCreate
from app.services.validation import require_user


class IdentityService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.roles = RoleRepository(session)
        self.permissions = PermissionRepository(session)
        self.assignments = UserRoleRepository(session)

    async def create_permission(self, payload: PermissionCreate) -> Permission:
        return await self.permissions.create(**payload.model_dump())

    async def list_permissions(self) -> list[Permission]:
        return await self.permissions.list_all()

    async def create_role(self, *, organization_id: str, payload: RoleCreate) -> Role:
        existing = await self.roles.get_by_slug(
            organization_id=organization_id, slug=payload.slug
        )
        if existing is not None:
            raise ConflictError("A role with this slug already exists.")

        permission_ids: list[str] = []
        for code in payload.permission_codes:
            permission = await self.permissions.get_by_code(code)
            if permission is None:
                raise NotFoundError(f"Permission {code!r} was not found.")
            permission_ids.append(permission.id)

        role = await self.roles.create(
            organization_id=organization_id,
            name=payload.name,
            slug=payload.slug,
            description=payload.description,
        )
        for permission_id in permission_ids:
            await self.roles.add_permission(role_id=role.id, permission_id=permission_id)
        return role

    async def list_roles(self, *, organization_id: str) -> list[Role]:
        return await self.roles.list(organization_id=organization_id, limit=200)

    async def list_role_permissions(
        self, *, organization_id: str, role_id: str
    ) -> list[Permission]:
        role = await self.roles.get(organization_id=organization_id, entity_id=role_id)
        if role is None:
            raise NotFoundError("The role was not found.")
        return await self.roles.list_permissions(role_id=role_id)

    async def assign_role(
        self, *, organization_id: str, user_id: str, role_id: str
    ) -> UserRole:
        await require_user(self.session, organization_id=organization_id, user_id=user_id)
        role = await self.roles.get(organization_id=organization_id, entity_id=role_id)
        if role is None:
            raise NotFoundError("The role was not found.")
        return await self.assignments.assign(
            organization_id=organization_id, user_id=user_id, role_id=role_id
        )

    async def list_user_roles(
        self, *, organization_id: str, user_id: str
    ) -> list[Role]:
        await require_user(self.session, organization_id=organization_id, user_id=user_id)
        return await self.assignments.list_roles_for_user(
            organization_id=organization_id, user_id=user_id
        )
