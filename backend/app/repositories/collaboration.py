"""Conversation, message, document and knowledge repositories."""

from __future__ import annotations

from sqlalchemy import func, select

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

    async def get_by_source(
        self, *, organization_id: str, source: str, source_record_id: str
    ) -> Document | None:
        stmt = select(Document).where(
            *self._scoped_where(organization_id),
            Document.source == source,
            Document.source_record_id == source_record_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()


class KnowledgeRecordRepository(BaseRepository[KnowledgeRecord]):
    model = KnowledgeRecord

    async def get_by_source(
        self, *, organization_id: str, source: str, source_record_id: str
    ) -> KnowledgeRecord | None:
        stmt = select(KnowledgeRecord).where(
            *self._scoped_where(organization_id),
            KnowledgeRecord.source == source,
            KnowledgeRecord.source_record_id == source_record_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()
