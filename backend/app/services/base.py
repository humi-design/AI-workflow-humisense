"""Shared service primitives."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.database.base import Base
from app.repositories.base import BaseRepository

ModelT = TypeVar("ModelT", bound=Base)


class CrudService(Generic[ModelT]):
    """Tenant-scoped CRUD shared by catalogue-style entities."""

    model: type[ModelT]
    repository: type[BaseRepository[ModelT]]

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = self.repository(session)

    async def create(self, *, organization_id: str, values: dict[str, Any]) -> ModelT:
        instance = self.model(organization_id=organization_id, **values)
        return await self.repo.add(instance)

    async def get_or_404(self, *, organization_id: str, entity_id: str) -> ModelT:
        instance = await self.repo.get(organization_id=organization_id, entity_id=entity_id)
        if instance is None:
            raise NotFoundError("The requested resource was not found.")
        return instance

    async def list(
        self, *, organization_id: str, limit: int = 50, offset: int = 0
    ) -> list[ModelT]:
        return await self.repo.list(organization_id=organization_id, limit=limit, offset=offset)

    async def update(self, instance: ModelT, values: dict[str, Any]) -> ModelT:
        return await self.repo.update(instance, values)

    async def delete(self, instance: ModelT) -> None:
        await self.repo.soft_delete(instance)
