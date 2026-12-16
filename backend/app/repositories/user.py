"""User repository."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from app.models.enums import MembershipStatus
from app.models.membership import OrganizationMembership
from app.models.user import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    model = User

    async def get_by_email(self, *, organization_id: str, email: str) -> User | None:
        stmt = select(User).where(
            self._tenant_clause(organization_id),
            User.email == email,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_for_member(self, *, organization_id: str, user_id: str) -> User | None:
        stmt = (
            select(User)
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .where(
                User.id == user_id,
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
            )
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_global(self, user_id: str) -> User | None:
        stmt = select(User).where(User.id == user_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_email_global(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email.lower().strip())
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_platform_admins(self) -> list[User]:
        stmt = select(User).where(User.is_superuser.is_(True)).order_by(User.email)
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_by_email_global(self, email: str) -> list[User]:
        stmt = select(User).where(User.email == email).order_by(User.created_at)
        return list((await self._session.execute(stmt)).scalars().all())

    async def mark_login(self, user: User, *, when: datetime) -> None:
        user.last_login_at = when
        await self._session.flush()

    async def set_password(self, user: User, *, hashed_password: str) -> None:
        user.hashed_password = hashed_password
        await self._session.flush()

    async def create(
        self,
        *,
        organization_id: str,
        email: str,
        hashed_password: str,
        full_name: str | None = None,
        is_superuser: bool = False,
    ) -> User:
        user = User(
            organization_id=organization_id,
            email=email,
            hashed_password=hashed_password,
            full_name=full_name,
            is_superuser=is_superuser,
        )
        return await self.add(user)
