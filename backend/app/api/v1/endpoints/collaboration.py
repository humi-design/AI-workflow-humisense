"""Conversation, document and knowledge routes."""

from __future__ import annotations

from fastapi import APIRouter, Query, status

from app.api.deps import DbSessionDep, PrincipalDep
from app.schemas.collaboration import (
    ConversationCreate,
    ConversationRead,
    DocumentCreate,
    DocumentRead,
    KnowledgeRecordCreate,
    KnowledgeRecordRead,
    MessageCreate,
    MessageRead,
)
from app.services.collaboration import (
    ConversationService,
    DocumentService,
    KnowledgeService,
)

router = APIRouter(tags=["collaboration"])


@router.post(
    "/conversations",
    response_model=ConversationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a conversation",
)
async def create_conversation(
    payload: ConversationCreate, principal: PrincipalDep, session: DbSessionDep
) -> ConversationRead:
    conversation = await ConversationService(session).create(
        organization_id=principal.organization_id,
        payload=payload,
        created_by_user_id=principal.user_id,
    )
    return ConversationRead.model_validate(conversation)


@router.get(
    "/conversations", response_model=list[ConversationRead], summary="List conversations"
)
async def list_conversations(
    principal: PrincipalDep,
    session: DbSessionDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ConversationRead]:
    conversations = await ConversationService(session).list(
        organization_id=principal.organization_id, limit=limit, offset=offset
    )
    return [ConversationRead.model_validate(item) for item in conversations]


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationRead,
    summary="Get a conversation",
)
async def get_conversation(
    conversation_id: str, principal: PrincipalDep, session: DbSessionDep
) -> ConversationRead:
    conversation = await ConversationService(session).get_or_404(
        organization_id=principal.organization_id, conversation_id=conversation_id
    )
    return ConversationRead.model_validate(conversation)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=MessageRead,
    status_code=status.HTTP_201_CREATED,
    summary="Append a message",
)
async def create_message(
    conversation_id: str,
    payload: MessageCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> MessageRead:
    message = await ConversationService(session).add_message(
        organization_id=principal.organization_id,
        conversation_id=conversation_id,
        payload=payload,
        sender_user_id=principal.user_id,
    )
    return MessageRead.model_validate(message)


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[MessageRead],
    summary="List messages",
)
async def list_messages(
    conversation_id: str, principal: PrincipalDep, session: DbSessionDep
) -> list[MessageRead]:
    messages = await ConversationService(session).list_messages(
        organization_id=principal.organization_id, conversation_id=conversation_id
    )
    return [MessageRead.model_validate(item) for item in messages]


@router.post(
    "/documents",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a document",
)
async def create_document(
    payload: DocumentCreate, principal: PrincipalDep, session: DbSessionDep
) -> DocumentRead:
    document = await DocumentService(session).create(
        organization_id=principal.organization_id, payload=payload
    )
    return DocumentRead.model_validate(document)


@router.get("/documents", response_model=list[DocumentRead], summary="List documents")
async def list_documents(
    principal: PrincipalDep,
    session: DbSessionDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[DocumentRead]:
    documents = await DocumentService(session).list(
        organization_id=principal.organization_id, limit=limit, offset=offset
    )
    return [DocumentRead.model_validate(item) for item in documents]


@router.get(
    "/documents/{document_id}", response_model=DocumentRead, summary="Get a document"
)
async def get_document(
    document_id: str, principal: PrincipalDep, session: DbSessionDep
) -> DocumentRead:
    document = await DocumentService(session).get_or_404(
        organization_id=principal.organization_id, document_id=document_id
    )
    return DocumentRead.model_validate(document)


@router.post(
    "/knowledge-records",
    response_model=KnowledgeRecordRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a knowledge record",
)
async def create_knowledge_record(
    payload: KnowledgeRecordCreate, principal: PrincipalDep, session: DbSessionDep
) -> KnowledgeRecordRead:
    record = await KnowledgeService(session).create(
        organization_id=principal.organization_id, payload=payload
    )
    return KnowledgeRecordRead.model_validate(record)


@router.get(
    "/knowledge-records",
    response_model=list[KnowledgeRecordRead],
    summary="List knowledge records",
)
async def list_knowledge_records(
    principal: PrincipalDep,
    session: DbSessionDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[KnowledgeRecordRead]:
    records = await KnowledgeService(session).list(
        organization_id=principal.organization_id, limit=limit, offset=offset
    )
    return [KnowledgeRecordRead.model_validate(item) for item in records]


@router.get(
    "/knowledge-records/{record_id}",
    response_model=KnowledgeRecordRead,
    summary="Get a knowledge record",
)
async def get_knowledge_record(
    record_id: str, principal: PrincipalDep, session: DbSessionDep
) -> KnowledgeRecordRead:
    record = await KnowledgeService(session).get_or_404(
        organization_id=principal.organization_id, record_id=record_id
    )
    return KnowledgeRecordRead.model_validate(record)
