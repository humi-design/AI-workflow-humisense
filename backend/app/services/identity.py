"""Role and permission service."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.models.identity import Permission, Role, UserRole
from app.repositories.identity import (
    PermissionRepository,
    RoleRepository,
    UserRoleRepository,
)
from app.schemas.identity import PermissionCreate, RoleCreate
from app.services.operations import AuditService
from app.services.validation import require_user


class IdentityService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.roles = RoleRepository(session)
        self.permissions = PermissionRepository(session)
        self.assignments = UserRoleRepository(session)
        self.audit = AuditService(session)

    async def create_permission(
        self, payload: PermissionCreate, *, actor_user_id: str
    ) -> Permission:
        permission = await self.permissions.create(**payload.model_dump())
        await self.audit.record(
            organization_id=None,
            action="permission.created",
            entity_type="permission",
            entity_id=permission.id,
            actor_user_id=actor_user_id,
            after={"code": permission.code},
        )
        return permission

    async def list_permissions(self) -> list[Permission]:
        return await self.permissions.list_all()

    async def _actor_role_slugs(
        self, *, organization_id: str, actor_user_id: str
    ) -> set[str]:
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

    async def create_role(
        self,
        *,
        organization_id: str,
        payload: RoleCreate,
        actor_user_id: str,
        actor_permissions: set[str] | frozenset[str] = frozenset(),
    ) -> Role:
        existing = await self.roles.get_by_slug(
            organization_id=organization_id, slug=payload.slug
        )
        if existing is not None:
            raise ConflictError("A role with this slug already exists.")
        if not set(payload.permission_codes).issubset(actor_permissions):
            raise ForbiddenError("You cannot grant permissions you do not hold.")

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
        await self.audit.record(
            organization_id=organization_id,
            action="role.created",
            entity_type="role",
            entity_id=role.id,
            actor_user_id=actor_user_id,
            after={"slug": role.slug, "permission_codes": payload.permission_codes},
        )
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
        self,
        *,
        organization_id: str,
        user_id: str,
        role_id: str,
        actor_user_id: str,
    ) -> UserRole:
        await require_user(self.session, organization_id=organization_id, user_id=user_id)
        role = await self.roles.get(organization_id=organization_id, entity_id=role_id)
        if role is None:
            raise NotFoundError("The role was not found.")
        await self._assert_can_assign_role(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            role=role,
        )
        assignment = await self.assignments.assign(
            organization_id=organization_id, user_id=user_id, role_id=role_id
        )
        await self.audit.record(
            organization_id=organization_id,
            action="role.assigned",
            entity_type="user",
            entity_id=user_id,
            actor_user_id=actor_user_id,
            after={"role_id": role_id},
        )
        return assignment

    async def list_user_roles(
        self, *, organization_id: str, user_id: str
    ) -> list[Role]:
        await require_user(self.session, organization_id=organization_id, user_id=user_id)
        return await self.assignments.list_roles_for_user(
            organization_id=organization_id, user_id=user_id
        )
