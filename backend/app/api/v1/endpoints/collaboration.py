"""Conversation, document and knowledge routes."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status
from fastapi.responses import FileResponse

from app.api.deps import DbSessionDep, PrincipalDep, SettingsDep
from app.core.errors import PayloadTooLargeError
from app.core.logging import get_request_id
from app.schemas.collaboration import (
    ConversationCreate,
    ConversationRead,
    DocumentCreate,
    DocumentRead,
    DocumentUpdate,
    DocumentVersionRead,
    KnowledgeRecordCreate,
    KnowledgeRecordRead,
    KnowledgeRecordUpdate,
    MessageCreate,
    MessageRead,
)
from app.services.collaboration import (
    ConversationService,
    DocumentService,
    KnowledgeService,
)
from app.services.operations import AuditService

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


@router.get("/conversations", response_model=list[ConversationRead], summary="List conversations")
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
    "/documents/upload",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a document",
)
async def upload_document(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    document_type: str = Form(default="document"),
    work_item_id: str | None = Form(default=None),
    task_id: str | None = Form(default=None),
) -> DocumentRead:
    data = await file.read(settings.document_max_bytes + 1)
    if len(data) > settings.document_max_bytes:
        raise PayloadTooLargeError(
            f"The document exceeds the {settings.document_max_bytes} byte limit."
        )
    document = await DocumentService(session, settings=settings).upload(
        organization_id=principal.organization_id,
        data=data,
        filename=file.filename or "document",
        content_type=file.content_type,
        title=title,
        document_type=document_type,
        work_item_id=work_item_id,
        task_id=task_id,
        uploaded_by_user_id=principal.user_id,
    )
    return DocumentRead.model_validate(document)


@router.post(
    "/documents/{document_id}/versions",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a new document version",
)
async def upload_document_version(
    document_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    file: UploadFile = File(...),
) -> DocumentRead:
    data = await file.read(settings.document_max_bytes + 1)
    if len(data) > settings.document_max_bytes:
        raise PayloadTooLargeError(
            f"The document exceeds the {settings.document_max_bytes} byte limit."
        )
    document = await DocumentService(session, settings=settings).upload_version(
        organization_id=principal.organization_id,
        document_id=document_id,
        data=data,
        filename=file.filename or "document",
        content_type=file.content_type,
        uploaded_by_user_id=principal.user_id,
    )
    return DocumentRead.model_validate(document)


@router.get(
    "/documents/{document_id}/versions",
    response_model=list[DocumentVersionRead],
    summary="List document versions",
)
async def list_document_versions(
    document_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> list[DocumentVersionRead]:
    document = await DocumentService(session, settings=settings).get_or_404(
        organization_id=principal.organization_id, document_id=document_id
    )
    return [
        DocumentVersionRead.model_validate(item)
        for item in (document.metadata_json or {}).get("versions", [])
    ]


@router.get(
    "/documents/{document_id}/download",
    summary="Download a document version",
)
async def download_document(
    document_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    version: int | None = Query(default=None, ge=1),
) -> FileResponse:
    service = DocumentService(session, settings=settings)
    document = await service.get_or_404(
        organization_id=principal.organization_id, document_id=document_id
    )
    path, media_type, filename = service.resolve_download(document, version=version)
    await AuditService(session).record(
        organization_id=principal.organization_id,
        action="document.downloaded",
        entity_type="document",
        entity_id=document.id,
        actor_user_id=principal.user_id,
        after={
            "version": version or (document.metadata_json or {}).get("version", 1),
            "filename": filename,
        },
        request_id=get_request_id(),
    )
    return FileResponse(path, media_type=media_type, filename=filename)


@router.patch(
    "/documents/{document_id}",
    response_model=DocumentRead,
    summary="Update document metadata",
)
async def update_document(
    document_id: str,
    payload: DocumentUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> DocumentRead:
    document = await DocumentService(session, settings=settings).update(
        organization_id=principal.organization_id,
        document_id=document_id,
        payload=payload,
    )
    return DocumentRead.model_validate(document)


@router.delete(
    "/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Archive a document",
)
async def delete_document(
    document_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> Response:
    await DocumentService(session, settings=settings).delete(
        organization_id=principal.organization_id, document_id=document_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/documents",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a document",
)
async def create_document(
    payload: DocumentCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> DocumentRead:
    document = await DocumentService(session, settings=settings).create(
        organization_id=principal.organization_id, payload=payload
    )
    return DocumentRead.model_validate(document)


@router.get("/documents", response_model=list[DocumentRead], summary="List documents")
async def list_documents(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    q: str | None = Query(default=None, max_length=200),
    document_type: str | None = Query(default=None, max_length=80),
    status_filter: str | None = Query(default=None, alias="status", max_length=40),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[DocumentRead]:
    documents = await DocumentService(session, settings=settings).list(
        organization_id=principal.organization_id,
        query=q,
        document_type=document_type,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return [DocumentRead.model_validate(item) for item in documents]


@router.get("/documents/{document_id}", response_model=DocumentRead, summary="Get a document")
async def get_document(
    document_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> DocumentRead:
    document = await DocumentService(session, settings=settings).get_or_404(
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
    q: str | None = Query(default=None, max_length=200),
    knowledge_type: str | None = Query(default=None, max_length=80),
    status_filter: str | None = Query(default=None, alias="status", max_length=40),
    tag: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[KnowledgeRecordRead]:
    records = await KnowledgeService(session).list(
        organization_id=principal.organization_id,
        query=q,
        knowledge_type=knowledge_type,
        status=status_filter,
        tag=tag,
        limit=limit,
        offset=offset,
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


@router.patch(
    "/knowledge-records/{record_id}",
    response_model=KnowledgeRecordRead,
    summary="Update a knowledge record",
)
async def update_knowledge_record(
    record_id: str,
    payload: KnowledgeRecordUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> KnowledgeRecordRead:
    record = await KnowledgeService(session).update(
        organization_id=principal.organization_id,
        record_id=record_id,
        payload=payload,
    )
    return KnowledgeRecordRead.model_validate(record)


@router.delete(
    "/knowledge-records/{record_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Archive a knowledge record",
)
async def delete_knowledge_record(
    record_id: str, principal: PrincipalDep, session: DbSessionDep
) -> Response:
    await KnowledgeService(session).delete(
        organization_id=principal.organization_id, record_id=record_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
