"""Organization-scoped repository base.

Every read and write takes ``organization_id`` explicitly. This makes tenant
isolation the default instead of something each query must remember.
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    model: type[ModelT]
    tenant_column: str = "organization_id"

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _tenant_clause(self, organization_id: str) -> Any:
        if not organization_id:
            raise ValueError("organization_id is required for every repository call")
        return getattr(self.model, self.tenant_column) == organization_id

    async def get(self, *, organization_id: str, entity_id: str) -> ModelT | None:
        stmt = select(self.model).where(
            self.model.id == entity_id,
            self._tenant_clause(organization_id),
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list(
        self, *, organization_id: str, limit: int = 50, offset: int = 0
    ) -> list[ModelT]:
        stmt = (
            select(self.model)
            .where(self._tenant_clause(organization_id))
            .order_by(self.model.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def count(self, *, organization_id: str) -> int:
        stmt = select(func.count()).select_from(self.model).where(
            self._tenant_clause(organization_id)
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def add(self, instance: ModelT) -> ModelT:
        self._session.add(instance)
        await self._session.flush()
        await self._session.refresh(instance)
        return instance

    async def delete(self, instance: ModelT) -> None:
        await self._session.delete(instance)
        await self._session.flush()
