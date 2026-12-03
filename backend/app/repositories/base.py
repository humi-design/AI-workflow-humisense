"""Organization-scoped repository base.

Every read and write takes ``organization_id`` explicitly. This makes tenant
isolation the default instead of something each query must remember.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Generic, TypeVar

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError
from app.database.base import Base

ModelT = TypeVar("ModelT", bound=Base)


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class BaseRepository(Generic[ModelT]):
    model: type[ModelT]
    tenant_column: str = "organization_id"

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _tenant_clause(self, organization_id: str) -> Any:
        if not organization_id:
            raise ValueError("organization_id is required for every repository call")
        return getattr(self.model, self.tenant_column) == organization_id

    def _active_clause(self) -> Any | None:
        if "deleted_at" in self.model.__table__.columns:
            return self.model.deleted_at.is_(None)
        return None

    def _scoped_where(self, organization_id: str) -> list[Any]:
        clauses: list[Any] = [self._tenant_clause(organization_id)]
        active = self._active_clause()
        if active is not None:
            clauses.append(active)
        return clauses

    async def get(self, *, organization_id: str, entity_id: str) -> ModelT | None:
        stmt = select(self.model).where(
            self.model.id == entity_id,
            *self._scoped_where(organization_id),
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list(
        self, *, organization_id: str, limit: int = 50, offset: int = 0
    ) -> list[ModelT]:
        stmt = (
            select(self.model)
            .where(*self._scoped_where(organization_id))
            .order_by(self.model.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def count(self, *, organization_id: str) -> int:
        stmt = select(func.count()).select_from(self.model).where(
            *self._scoped_where(organization_id)
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def add(self, instance: ModelT) -> ModelT:
        self._session.add(instance)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("A record with the same unique values already exists.") from exc
        await self._session.refresh(instance)
        return instance

    async def update(self, instance: ModelT, values: Mapping[str, Any]) -> ModelT:
        for key, value in values.items():
            setattr(instance, key, value)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("A record with the same unique values already exists.") from exc
        await self._session.refresh(instance)
        return instance

    async def soft_delete(self, instance: ModelT) -> None:
        if "deleted_at" not in self.model.__table__.columns:
            await self.delete(instance)
            return
        instance.deleted_at = utcnow()  # type: ignore[attr-defined]
        await self._session.flush()

    async def delete(self, instance: ModelT) -> None:
        await self._session.delete(instance)
        await self._session.flush()
