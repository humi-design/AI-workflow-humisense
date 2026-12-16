"""Conversation, message, document and knowledge repositories."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, or_, select

from app.models.collaboration import Conversation, Document, KnowledgeRecord, Message
from app.models.enums import ConversationStatus
from app.repositories.base import BaseRepository


class ConversationRepository(BaseRepository[Conversation]):
    model = Conversation

    async def list_filtered(
        self,
        *,
        organization_id: str,
        status: ConversationStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Conversation]:
        conditions = self._scoped_where(organization_id)
        if status is not None:
            conditions.append(Conversation.status == status)
        stmt = (
            select(Conversation)
            .where(*conditions)
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_non_companion(
        self, *, organization_id: str, limit: int = 50, offset: int = 0
    ) -> list[Conversation]:
        surface = Conversation.metadata_json["surface"].as_string()
        stmt = (
            select(Conversation)
            .where(
                *self._scoped_where(organization_id),
                or_(surface.is_(None), surface != "companion"),
            )
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_surface_for_user(
        self,
        *,
        organization_id: str,
        user_id: str,
        surface: str,
        query: str | None = None,
        updated_after: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Conversation]:
        conditions = [
            *self._scoped_where(organization_id),
            Conversation.created_by_user_id == user_id,
            Conversation.metadata_json["surface"].as_string() == surface,
        ]
        if updated_after is not None:
            conditions.append(Conversation.updated_at >= updated_after)
        if query:
            pattern = f"%{query.strip()}%"
            matching_ids = select(Message.conversation_id).where(
                Message.organization_id == organization_id,
                Message.content.like(pattern),
            )
            conditions.append(
                or_(Conversation.title.like(pattern), Conversation.id.in_(matching_ids))
            )
        stmt = (
            select(Conversation)
            .where(*conditions)
            .order_by(Conversation.updated_at.desc())
            .limit(min(max(limit, 1), 200))
            .offset(max(offset, 0))
        )
        return list((await self._session.execute(stmt)).scalars().all())


class MessageRepository(BaseRepository[Message]):
    model = Message

    async def next_sequence(self, *, organization_id: str, conversation_id: str) -> int:
        stmt = select(func.coalesce(func.max(Message.sequence), 0)).where(
            self._tenant_clause(organization_id),
            Message.conversation_id == conversation_id,
        )
        return int((await self._session.execute(stmt)).scalar_one()) + 1

    async def list_for_conversation(
        self, *, organization_id: str, conversation_id: str
    ) -> list[Message]:
        stmt = (
            select(Message)
            .where(
                self._tenant_clause(organization_id),
                Message.conversation_id == conversation_id,
            )
            .order_by(Message.sequence)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class DocumentRepository(BaseRepository[Document]):
    model = Document

    async def search(
        self,
        *,
        organization_id: str,
        query: str | None = None,
        document_type: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Document]:
        conditions = self._scoped_where(organization_id)
        if query:
            pattern = f"%{query.strip()}%"
            conditions.append(
                or_(
                    Document.title.like(pattern),
                    Document.source.like(pattern),
                    Document.document_type.like(pattern),
                )
            )
        if document_type:
            conditions.append(Document.document_type == document_type)
        if status:
            conditions.append(Document.status == status)
        stmt = (
            select(Document)
            .where(*conditions)
            .order_by(Document.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_by_source(
        self, *, organization_id: str, source: str, source_record_id: str
    ) -> Document | None:
        stmt = select(Document).where(
            *self._scoped_where(organization_id),
            Document.source == source,
            Document.source_record_id == source_record_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_unlinked(
        self, *, organization_id: str, limit: int = 200, offset: int = 0
    ) -> list[Document]:
        stmt = (
            select(Document)
            .where(
                *self._scoped_where(organization_id),
                Document.work_item_id.is_(None),
                Document.task_id.is_(None),
            )
            .order_by(Document.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_for_work_item(
        self, *, organization_id: str, work_item_id: str
    ) -> list[Document]:
        stmt = (
            select(Document)
            .where(
                *self._scoped_where(organization_id),
                Document.work_item_id == work_item_id,
            )
            .order_by(Document.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_for_task(self, *, organization_id: str, task_id: str) -> list[Document]:
        stmt = (
            select(Document)
            .where(
                *self._scoped_where(organization_id),
                Document.task_id == task_id,
            )
            .order_by(Document.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())


class KnowledgeRecordRepository(BaseRepository[KnowledgeRecord]):
    model = KnowledgeRecord

    async def search(
        self,
        *,
        organization_id: str,
        query: str | None = None,
        knowledge_type: str | None = None,
        status: str | None = None,
        tag: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[KnowledgeRecord]:
        conditions = self._scoped_where(organization_id)
        if query:
            pattern = f"%{query.strip()}%"
            conditions.append(
                or_(
                    KnowledgeRecord.title.like(pattern),
                    KnowledgeRecord.content.like(pattern),
                    KnowledgeRecord.summary.like(pattern),
                )
            )
        if knowledge_type:
            conditions.append(KnowledgeRecord.knowledge_type == knowledge_type)
        if status:
            conditions.append(KnowledgeRecord.status == status)
        stmt = (
            select(KnowledgeRecord)
            .where(*conditions)
            .order_by(KnowledgeRecord.updated_at.desc())
            .limit(limit * 4 if tag else limit)
            .offset(offset)
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        if tag:
            rows = [row for row in rows if tag in (row.tags or [])][:limit]
        return rows

    async def get_by_source(
        self, *, organization_id: str, source: str, source_record_id: str
    ) -> KnowledgeRecord | None:
        stmt = select(KnowledgeRecord).where(
            *self._scoped_where(organization_id),
            KnowledgeRecord.source == source,
            KnowledgeRecord.source_record_id == source_record_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()
