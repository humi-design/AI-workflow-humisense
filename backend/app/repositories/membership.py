"""Organization membership and invitation repositories."""

from __future__ import annotations

from sqlalchemy import func, select

from app.models.enums import MembershipStatus
from app.models.identity import Role, UserRole
from app.models.membership import OrganizationInvitation, OrganizationMembership
from app.models.user import User
from app.repositories.base import BaseRepository


class MembershipRepository(BaseRepository[OrganizationMembership]):
    model = OrganizationMembership

    async def get_by_org_user(
        self, *, organization_id: str, user_id: str
    ) -> OrganizationMembership | None:
        stmt = select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_for_user(self, user_id: str) -> list[OrganizationMembership]:
        stmt = (
            select(OrganizationMembership)
            .where(OrganizationMembership.user_id == user_id)
            .order_by(OrganizationMembership.created_at)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_for_org(
        self, *, organization_id: str, limit: int = 200, offset: int = 0
    ) -> list[OrganizationMembership]:
        stmt = (
            select(OrganizationMembership)
            .where(OrganizationMembership.organization_id == organization_id)
            .order_by(OrganizationMembership.created_at)
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def count_active_administrators(self, *, organization_id: str) -> int:
        stmt = (
            select(func.count(func.distinct(OrganizationMembership.user_id)))
            .select_from(OrganizationMembership)
            .join(UserRole, UserRole.user_id == OrganizationMembership.user_id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
                UserRole.organization_id == organization_id,
                Role.organization_id == organization_id,
                Role.slug.in_(("owner", "admin", "superadmin")),
            )
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def list_active_admin_users(self, *, organization_id: str) -> list[User]:
        stmt = (
            select(User)
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
                UserRole.organization_id == organization_id,
                Role.organization_id == organization_id,
                Role.slug.in_(("owner", "admin", "superadmin")),
            )
            .distinct()
            .order_by(User.email)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def count_active_owners(self, *, organization_id: str) -> int:
        stmt = (
            select(func.count())
            .select_from(OrganizationMembership)
            .join(UserRole, UserRole.user_id == OrganizationMembership.user_id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
                UserRole.organization_id == organization_id,
                Role.organization_id == organization_id,
                Role.slug == "owner",
            )
        )
        return int((await self._session.execute(stmt)).scalar_one())


class InvitationRepository(BaseRepository[OrganizationInvitation]):
    model = OrganizationInvitation

    async def get_by_hash(
        self, token_hash: str, *, for_update: bool = False
    ) -> OrganizationInvitation | None:
        stmt = select(OrganizationInvitation).where(
            OrganizationInvitation.token_hash == token_hash
        )
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_for_org(
        self, *, organization_id: str, limit: int = 200, offset: int = 0
    ) -> list[OrganizationInvitation]:
        stmt = (
            select(OrganizationInvitation)
            .where(OrganizationInvitation.organization_id == organization_id)
            .order_by(OrganizationInvitation.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())
