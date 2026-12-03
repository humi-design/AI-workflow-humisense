"""Conversation, document and knowledge services."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models.collaboration import Conversation, Document, KnowledgeRecord, Message
from app.repositories.base import utcnow
from app.repositories.collaboration import (
    ConversationRepository,
    DocumentRepository,
    KnowledgeRecordRepository,
    MessageRepository,
)
from app.schemas.collaboration import (
    ConversationCreate,
    DocumentCreate,
    KnowledgeRecordCreate,
    MessageCreate,
)
from app.services.validation import (
    require_document,
    require_employee,
    require_task,
    require_user,
    require_work_item,
)


class ConversationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = ConversationRepository(session)
        self.messages = MessageRepository(session)

    async def create(
        self, *, organization_id: str, payload: ConversationCreate, created_by_user_id: str
    ) -> Conversation:
        await require_user(
            self.session, organization_id=organization_id, user_id=created_by_user_id
        )
        await require_task(
            self.session, organization_id=organization_id, task_id=payload.task_id
        )
        await require_employee(
            self.session,
            organization_id=organization_id,
            employee_id=payload.employee_id,
        )
        return await self.repo.add(
            Conversation(
                organization_id=organization_id,
                created_by_user_id=created_by_user_id,
                **payload.model_dump(),
            )
        )

    async def list(
        self, *, organization_id: str, limit: int = 50, offset: int = 0
    ) -> list[Conversation]:
        return await self.repo.list(
            organization_id=organization_id, limit=limit, offset=offset
        )

    async def get_or_404(
        self, *, organization_id: str, conversation_id: str
    ) -> Conversation:
        conversation = await self.repo.get(
            organization_id=organization_id, entity_id=conversation_id
        )
        if conversation is None:
            raise NotFoundError("The conversation was not found.")
        return conversation

    async def add_message(
        self,
        *,
        organization_id: str,
        conversation_id: str,
        payload: MessageCreate,
        sender_user_id: str,
    ) -> Message:
        conversation = await self.get_or_404(
            organization_id=organization_id, conversation_id=conversation_id
        )
        await require_user(
            self.session, organization_id=organization_id, user_id=sender_user_id
        )
        sequence = await self.messages.next_sequence(
            organization_id=organization_id, conversation_id=conversation_id
        )
        message = await self.messages.add(
            Message(
                organization_id=organization_id,
                conversation_id=conversation_id,
                sender_user_id=sender_user_id,
                sequence=sequence,
                role=payload.role,
                content=payload.content,
                token_count=payload.token_count,
                metadata_json=payload.metadata_json,
            )
        )
        conversation.last_message_at = utcnow()
        await self.session.flush()
        return message

    async def list_messages(
        self, *, organization_id: str, conversation_id: str
    ) -> list[Message]:
        await self.get_or_404(
            organization_id=organization_id, conversation_id=conversation_id
        )
        return await self.messages.list_for_conversation(
            organization_id=organization_id, conversation_id=conversation_id
        )


class DocumentService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = DocumentRepository(session)

    async def create(
        self, *, organization_id: str, payload: DocumentCreate
    ) -> Document:
        await require_work_item(
            self.session,
            organization_id=organization_id,
            work_item_id=payload.work_item_id,
        )
        await require_task(
            self.session, organization_id=organization_id, task_id=payload.task_id
        )
        return await self.repo.add(
            Document(organization_id=organization_id, **payload.model_dump())
        )

    async def list(
        self, *, organization_id: str, limit: int = 50, offset: int = 0
    ) -> list[Document]:
        return await self.repo.list(
            organization_id=organization_id, limit=limit, offset=offset
        )

    async def get_or_404(self, *, organization_id: str, document_id: str) -> Document:
        document = await self.repo.get(
            organization_id=organization_id, entity_id=document_id
        )
        if document is None:
            raise NotFoundError("The document was not found.")
        return document


class KnowledgeService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = KnowledgeRecordRepository(session)

    async def create(
        self, *, organization_id: str, payload: KnowledgeRecordCreate
    ) -> KnowledgeRecord:
        await require_document(
            self.session,
            organization_id=organization_id,
            document_id=payload.document_id,
        )
        await require_work_item(
            self.session,
            organization_id=organization_id,
            work_item_id=payload.work_item_id,
        )
        await require_task(
            self.session, organization_id=organization_id, task_id=payload.task_id
        )
        return await self.repo.add(
            KnowledgeRecord(organization_id=organization_id, **payload.model_dump())
        )

    async def list(
        self, *, organization_id: str, limit: int = 50, offset: int = 0
    ) -> list[KnowledgeRecord]:
        return await self.repo.list(
            organization_id=organization_id, limit=limit, offset=offset
        )

    async def get_or_404(
        self, *, organization_id: str, record_id: str
    ) -> KnowledgeRecord:
        record = await self.repo.get(
            organization_id=organization_id, entity_id=record_id
        )
        if record is None:
            raise NotFoundError("The knowledge record was not found.")
        return record
