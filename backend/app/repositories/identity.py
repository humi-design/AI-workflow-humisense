"""Role, permission and role-assignment repositories."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError
from app.models.identity import Permission, Role, RolePermission, UserRole
from app.repositories.base import BaseRepository


class RoleRepository(BaseRepository[Role]):
    model = Role

    async def get_by_slug(self, *, organization_id: str, slug: str) -> Role | None:
        stmt = select(Role).where(
            *self._scoped_where(organization_id),
            Role.slug == slug,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def create(
        self,
        *,
        organization_id: str,
        name: str,
        slug: str,
        description: str | None = None,
        is_system: bool = False,
    ) -> Role:
        return await self.add(
            Role(
                organization_id=organization_id,
                name=name,
                slug=slug,
                description=description,
                is_system=is_system,
            )
        )

    async def list_permissions(self, *, role_id: str) -> list[Permission]:
        stmt = (
            select(Permission)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role_id)
            .order_by(Permission.code)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def remove_permission(self, *, role_id: str, permission_id: str) -> None:
        stmt = select(RolePermission).where(
            RolePermission.role_id == role_id,
            RolePermission.permission_id == permission_id,
        )
        assignment = (await self._session.execute(stmt)).scalar_one_or_none()
        if assignment is not None:
            await self._session.delete(assignment)
            await self._session.flush()

    async def add_permission(self, *, role_id: str, permission_id: str) -> None:
        self._session.add(RolePermission(role_id=role_id, permission_id=permission_id))
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("The permission is already assigned to this role.") from exc


class PermissionRepository:
    """Global catalogue; permissions are not tenant-owned."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_code(self, code: str) -> Permission | None:
        stmt = select(Permission).where(Permission.code == code)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_all(self) -> list[Permission]:
        stmt = select(Permission).order_by(Permission.category, Permission.code)
        return list((await self._session.execute(stmt)).scalars().all())

    async def codes_for_user(self, *, organization_id: str, user_id: str) -> set[str]:
        stmt = (
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(UserRole, UserRole.role_id == RolePermission.role_id)
            .where(
                UserRole.organization_id == organization_id,
                UserRole.user_id == user_id,
            )
        )
        return set((await self._session.execute(stmt)).scalars().all())

    async def user_ids_for_permission(
        self, *, organization_id: str, permission_code: str
    ) -> list[str]:
        from app.models.enums import MembershipStatus
        from app.models.membership import OrganizationMembership

        stmt = (
            select(UserRole.user_id)
            .join(RolePermission, RolePermission.role_id == UserRole.role_id)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .join(
                OrganizationMembership,
                OrganizationMembership.user_id == UserRole.user_id,
            )
            .where(
                UserRole.organization_id == organization_id,
                Permission.code == permission_code,
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
            )
            .distinct()
            .order_by(UserRole.user_id)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def create(
        self, *, code: str, name: str, description: str | None = None, category: str = "general"
    ) -> Permission:
        permission = Permission(code=code, name=name, description=description, category=category)
        self._session.add(permission)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("A permission with this code already exists.") from exc
        await self._session.refresh(permission)
        return permission


class UserRoleRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def assign(self, *, organization_id: str, user_id: str, role_id: str) -> UserRole:
        assignment = UserRole(organization_id=organization_id, user_id=user_id, role_id=role_id)
        self._session.add(assignment)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("The role is already assigned to this user.") from exc
        return assignment

    async def remove(self, *, organization_id: str, user_id: str, role_id: str) -> None:
        stmt = select(UserRole).where(
            UserRole.organization_id == organization_id,
            UserRole.user_id == user_id,
            UserRole.role_id == role_id,
        )
        assignment = (await self._session.execute(stmt)).scalar_one_or_none()
        if assignment is not None:
            await self._session.delete(assignment)
            await self._session.flush()

    async def list_roles_for_user(self, *, organization_id: str, user_id: str) -> list[Role]:
        stmt = (
            select(Role)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(
                UserRole.organization_id == organization_id,
                UserRole.user_id == user_id,
                Role.organization_id == organization_id,
            )
            .order_by(Role.name)
        )
        return list((await self._session.execute(stmt)).scalars().all())
