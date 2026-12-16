"""Organization-scoped repositories for the Layer 12 memory engine."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, or_, select

from app.models.memory import (
    MemoryChunk,
    MemoryFeedback,
    MemoryLearningEvent,
    MemoryRecord,
    MemoryVersion,
)
from app.repositories.base import BaseRepository


class MemoryRecordRepository(BaseRepository[MemoryRecord]):
    model = MemoryRecord

    async def get_by_content_hash(
        self, *, organization_id: str, content_hash: str
    ) -> MemoryRecord | None:
        stmt = select(MemoryRecord).where(
            *self._scoped_where(organization_id),
            MemoryRecord.content_hash == content_hash,
            MemoryRecord.duplicate_of_id.is_(None),
        )
        return (await self._session.execute(stmt)).scalars().first()

    async def get_by_source(
        self, *, organization_id: str, source: str, source_id: str
    ) -> MemoryRecord | None:
        stmt = select(MemoryRecord).where(
            *self._scoped_where(organization_id),
            MemoryRecord.source == source,
            MemoryRecord.source_id == source_id,
            MemoryRecord.duplicate_of_id.is_(None),
        )
        return (await self._session.execute(stmt)).scalars().first()

    async def list_filtered(
        self,
        *,
        organization_id: str,
        memory_types: list[str] | None = None,
        verification_statuses: list[str] | None = None,
        source: str | None = None,
        access_scope: str | None = None,
        department_id: str | None = None,
        owner_user_id: str | None = None,
        document_id: str | None = None,
        tag: str | None = None,
        include_duplicates: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[MemoryRecord]:
        conditions = self._scoped_where(organization_id)
        if memory_types:
            conditions.append(MemoryRecord.memory_type.in_(memory_types))
        if verification_statuses:
            conditions.append(MemoryRecord.verification_status.in_(verification_statuses))
        if source:
            conditions.append(MemoryRecord.source == source)
        if access_scope:
            conditions.append(MemoryRecord.access_scope == access_scope)
        if department_id:
            conditions.append(MemoryRecord.department_id == department_id)
        if owner_user_id:
            conditions.append(MemoryRecord.owner_user_id == owner_user_id)
        if document_id:
            conditions.append(MemoryRecord.document_id == document_id)
        if not include_duplicates:
            conditions.append(MemoryRecord.duplicate_of_id.is_(None))
        stmt = (
            select(MemoryRecord)
            .where(*conditions)
            .order_by(MemoryRecord.updated_at.desc())
            .limit(min(max(limit * (4 if tag else 1), 1), 2000))
            .offset(max(offset, 0))
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        if tag:
            rows = [row for row in rows if tag in (row.tags or [])][:limit]
        return rows

    async def list_for_ids(self, *, organization_id: str, ids: list[str]) -> list[MemoryRecord]:
        if not ids:
            return []
        stmt = select(MemoryRecord).where(
            *self._scoped_where(organization_id), MemoryRecord.id.in_(ids)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def search_keyword(
        self,
        *,
        organization_id: str,
        terms: list[str],
        limit: int = 200,
    ) -> list[MemoryRecord]:
        if not terms:
            return []
        pattern_clauses = [
            column.like(f"%{term}%")
            for term in terms[:8]
            for column in (MemoryRecord.title, MemoryRecord.summary, MemoryRecord.content)
        ]
        stmt = (
            select(MemoryRecord)
            .where(
                *self._scoped_where(organization_id),
                MemoryRecord.duplicate_of_id.is_(None),
                or_(*pattern_clauses),
            )
            .order_by(MemoryRecord.updated_at.desc())
            .limit(min(max(limit, 1), 500))
        )
        return list((await self._session.execute(stmt)).scalars().all())


class MemoryChunkRepository(BaseRepository[MemoryChunk]):
    model = MemoryChunk

    async def list_for_record(
        self, *, organization_id: str, memory_record_id: str
    ) -> list[MemoryChunk]:
        stmt = (
            select(MemoryChunk)
            .where(
                MemoryChunk.organization_id == organization_id,
                MemoryChunk.memory_record_id == memory_record_id,
            )
            .order_by(MemoryChunk.chunk_index)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_for_records(
        self, *, organization_id: str, memory_record_ids: list[str]
    ) -> list[MemoryChunk]:
        if not memory_record_ids:
            return []
        stmt = (
            select(MemoryChunk)
            .where(
                MemoryChunk.organization_id == organization_id,
                MemoryChunk.memory_record_id.in_(memory_record_ids),
            )
            .order_by(MemoryChunk.memory_record_id, MemoryChunk.chunk_index)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def delete_for_record(self, *, organization_id: str, memory_record_id: str) -> None:
        await self._session.execute(
            delete(MemoryChunk).where(
                MemoryChunk.organization_id == organization_id,
                MemoryChunk.memory_record_id == memory_record_id,
            )
        )


class MemoryVersionRepository(BaseRepository[MemoryVersion]):
    model = MemoryVersion

    async def list_for_record(
        self, *, organization_id: str, memory_record_id: str
    ) -> list[MemoryVersion]:
        stmt = (
            select(MemoryVersion)
            .where(
                MemoryVersion.organization_id == organization_id,
                MemoryVersion.memory_record_id == memory_record_id,
            )
            .order_by(MemoryVersion.version.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())


class MemoryFeedbackRepository(BaseRepository[MemoryFeedback]):
    model = MemoryFeedback

    async def list_for_record(
        self, *, organization_id: str, memory_record_id: str
    ) -> list[MemoryFeedback]:
        stmt = (
            select(MemoryFeedback)
            .where(
                MemoryFeedback.organization_id == organization_id,
                MemoryFeedback.memory_record_id == memory_record_id,
            )
            .order_by(MemoryFeedback.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def count_open(self, *, organization_id: str) -> int:
        from sqlalchemy import func

        stmt = (
            select(func.count())
            .select_from(MemoryFeedback)
            .where(
                MemoryFeedback.organization_id == organization_id,
                MemoryFeedback.status == "open",
            )
        )
        return int((await self._session.execute(stmt)).scalar_one())


class MemoryLearningEventRepository(BaseRepository[MemoryLearningEvent]):
    model = MemoryLearningEvent

    async def list_for_record(
        self, *, organization_id: str, memory_record_id: str
    ) -> list[MemoryLearningEvent]:
        stmt = (
            select(MemoryLearningEvent)
            .where(
                MemoryLearningEvent.organization_id == organization_id,
                MemoryLearningEvent.memory_record_id == memory_record_id,
            )
            .order_by(MemoryLearningEvent.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_filtered(
        self,
        *,
        organization_id: str,
        event_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[MemoryLearningEvent]:
        conditions: list[Any] = [MemoryLearningEvent.organization_id == organization_id]
        if event_type:
            conditions.append(MemoryLearningEvent.event_type == event_type)
        stmt = (
            select(MemoryLearningEvent)
            .where(*conditions)
            .order_by(MemoryLearningEvent.created_at.desc())
            .limit(min(max(limit, 1), 500))
            .offset(max(offset, 0))
        )
        return list((await self._session.execute(stmt)).scalars().all())
