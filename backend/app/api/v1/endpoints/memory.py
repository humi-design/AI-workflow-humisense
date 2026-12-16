"""Layer 12 organizational memory routes."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status

from app.api.deps import DbSessionDep, PrincipalDep, SettingsDep
from app.core.errors import PayloadTooLargeError
from app.memory.contracts import (
    MemoryAccessScope,
    MemorySearchMode,
    MemoryType,
    MemoryVerificationStatus,
)
from app.schemas.memory import (
    MemoryDetailRead,
    MemoryFeedbackCreate,
    MemoryFeedbackRead,
    MemoryIngestRead,
    MemoryLearningEventCreate,
    MemoryLearningEventRead,
    MemoryRecordCreate,
    MemoryRecordRead,
    MemoryRecordUpdate,
    MemorySearchResponse,
    MemorySearchResultRead,
    MemoryStatsRead,
    MemoryVersionRead,
)
from app.services.collaboration import DocumentService
from app.services.memory import MemoryService

router = APIRouter(prefix="/memory", tags=["memory"])


def _record_read(service: MemoryService, record: object, *, chunks: int = 0) -> MemoryRecordRead:
    return MemoryRecordRead.model_validate(
        service.to_read(record, chunk_count=chunks)  # type: ignore[arg-type]
    )


def _ingest_read(
    service: MemoryService,
    result: tuple[object, bool, int, str],
) -> MemoryIngestRead:
    record, duplicate, chunks, model = result
    return MemoryIngestRead(
        record=_record_read(service, record, chunks=chunks),
        duplicate=duplicate,
        chunks=chunks,
        embedding_model=model,
    )


@router.get("/search", response_model=MemorySearchResponse, summary="Search organizational memory")
async def search_memory(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    q: str = Query(default="", max_length=1000),
    mode: MemorySearchMode = Query(default=MemorySearchMode.HYBRID),
    memory_type: MemoryType | None = Query(default=None),
    verification_status: MemoryVerificationStatus | None = Query(default=None),
    source: str | None = Query(default=None, max_length=80),
    access_scope: MemoryAccessScope | None = Query(default=None),
    tag: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=20, ge=1, le=100),
) -> MemorySearchResponse:
    service = MemoryService(session, settings=settings)
    results = await service.search(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=principal.permissions,
        query=q,
        mode=mode,
        memory_types=[memory_type.value] if memory_type else None,
        verification_statuses=[verification_status.value] if verification_status else None,
        source=source,
        access_scope=access_scope.value if access_scope else None,
        tag=tag,
        limit=limit,
    )
    return MemorySearchResponse(
        query=q,
        mode=mode,
        total=len(results),
        results=[
            MemorySearchResultRead(
                record=service.to_read(item["record"]),  # type: ignore[arg-type]
                chunk=item["chunk"],
                section=item["section"],
                score=item["score"],
                keyword_score=item["keyword_score"],
                semantic_score=item["semantic_score"],
                source_rank=item["source_rank"],
                citation=item["citation"],
                mode=item["mode"],
            )
            for item in results
        ],
    )


@router.get("/records", response_model=list[MemoryRecordRead], summary="List memory records")
async def list_memory_records(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    memory_type: MemoryType | None = Query(default=None),
    verification_status: MemoryVerificationStatus | None = Query(default=None),
    source: str | None = Query(default=None, max_length=80),
    access_scope: MemoryAccessScope | None = Query(default=None),
    tag: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[MemoryRecordRead]:
    service = MemoryService(session, settings=settings)
    records = await service.list_records(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=principal.permissions,
        memory_type=memory_type.value if memory_type else None,
        verification_status=verification_status.value if verification_status else None,
        source=source,
        access_scope=access_scope.value if access_scope else None,
        tag=tag,
        limit=limit,
        offset=offset,
    )
    return [_record_read(service, record) for record in records]


@router.post(
    "/records",
    response_model=MemoryIngestRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a memory record",
)
async def create_memory_record(
    payload: MemoryRecordCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MemoryIngestRead:
    service = MemoryService(session, settings=settings)
    result = await service.create(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
        permissions=principal.permissions,
    )
    return _ingest_read(service, result)


@router.get("/records/{record_id}", response_model=MemoryDetailRead, summary="Get a memory record")
async def get_memory_record(
    record_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MemoryDetailRead:
    service = MemoryService(session, settings=settings)
    detail = await service.get_detail(
        organization_id=principal.organization_id,
        record_id=record_id,
        user_id=principal.user_id,
        permissions=principal.permissions,
    )
    return MemoryDetailRead.model_validate(detail)


@router.patch(
    "/records/{record_id}",
    response_model=MemoryIngestRead,
    summary="Update a memory record",
)
async def update_memory_record(
    record_id: str,
    payload: MemoryRecordUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MemoryIngestRead:
    service = MemoryService(session, settings=settings)
    result = await service.update(
        organization_id=principal.organization_id,
        record_id=record_id,
        payload=payload,
        actor_user_id=principal.user_id,
        permissions=principal.permissions,
    )
    record, chunks, model = result
    return _ingest_read(service, (record, False, chunks, model))


@router.delete(
    "/records/{record_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a memory record",
)
async def delete_memory_record(
    record_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> Response:
    await MemoryService(session, settings=settings).delete(
        organization_id=principal.organization_id,
        record_id=record_id,
        actor_user_id=principal.user_id,
        permissions=principal.permissions,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/records/{record_id}/feedback",
    response_model=MemoryFeedbackRead,
    status_code=status.HTTP_201_CREATED,
    summary="Confirm, correct or flag a memory record",
)
async def add_memory_feedback(
    record_id: str,
    payload: MemoryFeedbackCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MemoryFeedbackRead:
    service = MemoryService(session, settings=settings)
    item = await service.feedback(
        organization_id=principal.organization_id,
        record_id=record_id,
        payload=payload,
        actor_user_id=principal.user_id,
        permissions=principal.permissions,
    )
    return MemoryFeedbackRead.model_validate(service.to_feedback_read(item))


@router.get(
    "/records/{record_id}/feedback",
    response_model=list[MemoryFeedbackRead],
    summary="List memory feedback",
)
async def list_memory_feedback(
    record_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> list[MemoryFeedbackRead]:
    service = MemoryService(session, settings=settings)
    detail = await service.get_detail(
        organization_id=principal.organization_id,
        record_id=record_id,
        user_id=principal.user_id,
        permissions=principal.permissions,
    )
    return [MemoryFeedbackRead.model_validate(item) for item in detail["feedback"]]


@router.get(
    "/records/{record_id}/versions",
    response_model=list[MemoryVersionRead],
    summary="List memory record versions",
)
async def list_memory_versions(
    record_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> list[MemoryVersionRead]:
    service = MemoryService(session, settings=settings)
    detail = await service.get_detail(
        organization_id=principal.organization_id,
        record_id=record_id,
        user_id=principal.user_id,
        permissions=principal.permissions,
    )
    return [MemoryVersionRead.model_validate(item) for item in detail["versions"]]


@router.get("/stats", response_model=MemoryStatsRead, summary="Memory statistics")
async def memory_stats(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MemoryStatsRead:
    return MemoryStatsRead.model_validate(
        await MemoryService(session, settings=settings).stats(
            organization_id=principal.organization_id,
            user_id=principal.user_id,
            permissions=principal.permissions,
        )
    )


@router.post(
    "/ingest/upload",
    response_model=MemoryIngestRead,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and ingest a document into memory",
)
async def ingest_memory_upload(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    file: UploadFile = File(...),
    memory_type: MemoryType = Form(default=MemoryType.DOCUMENT_REPORT),
    access_scope: MemoryAccessScope = Form(default=MemoryAccessScope.ORGANIZATION),
    verification_status: MemoryVerificationStatus = Form(
        default=MemoryVerificationStatus.UNVERIFIED
    ),
    department_id: str | None = Form(default=None),
    tags: str | None = Form(default=None),
    title: str | None = Form(default=None),
    document_type: str = Form(default="document"),
) -> MemoryIngestRead:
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
        work_item_id=None,
        task_id=None,
        uploaded_by_user_id=principal.user_id,
    )
    service = MemoryService(session, settings=settings)
    result = await service.ingest_document(
        organization_id=principal.organization_id,
        document_id=document.id,
        actor_user_id=principal.user_id,
        permissions=principal.permissions,
        memory_type=memory_type,
        access_scope=access_scope,
        department_id=department_id,
        tags=[item.strip() for item in (tags or "").split(",") if item.strip()],
        verification_status=verification_status,
    )
    return _ingest_read(service, result)


@router.post(
    "/ingest/document/{document_id}",
    response_model=MemoryIngestRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest an existing document into memory",
)
async def ingest_existing_document(
    document_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    memory_type: MemoryType = Query(default=MemoryType.DOCUMENT_REPORT),
    access_scope: MemoryAccessScope = Query(default=MemoryAccessScope.ORGANIZATION),
    department_id: str | None = Query(default=None),
    tags: str | None = Query(default=None, max_length=500),
) -> MemoryIngestRead:
    service = MemoryService(session, settings=settings)
    result = await service.ingest_document(
        organization_id=principal.organization_id,
        document_id=document_id,
        actor_user_id=principal.user_id,
        permissions=principal.permissions,
        memory_type=memory_type,
        access_scope=access_scope,
        department_id=department_id,
        tags=[item.strip() for item in (tags or "").split(",") if item.strip()],
    )
    return _ingest_read(service, result)


@router.post(
    "/ingest/task/{task_id}",
    response_model=MemoryIngestRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a completed task result",
)
async def ingest_task_result(
    task_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MemoryIngestRead:
    service = MemoryService(session, settings=settings)
    result = await service.ingest_task(
        organization_id=principal.organization_id,
        task_id=task_id,
        actor_user_id=principal.user_id,
        permissions=principal.permissions,
    )
    return _ingest_read(service, result)


@router.post(
    "/ingest/investigation/{investigation_id}",
    response_model=MemoryIngestRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a Copilot investigation summary",
)
async def ingest_investigation_summary(
    investigation_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MemoryIngestRead:
    service = MemoryService(session, settings=settings)
    result = await service.ingest_investigation(
        organization_id=principal.organization_id,
        investigation_id=investigation_id,
        actor_user_id=principal.user_id,
        permissions=principal.permissions,
    )
    return _ingest_read(service, result)


@router.post(
    "/ingest/workflow/{run_id}",
    response_model=MemoryIngestRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a workflow outcome",
)
async def ingest_workflow_outcome(
    run_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MemoryIngestRead:
    service = MemoryService(session, settings=settings)
    result = await service.ingest_workflow(
        organization_id=principal.organization_id,
        run_id=run_id,
        actor_user_id=principal.user_id,
        permissions=principal.permissions,
    )
    return _ingest_read(service, result)


@router.post(
    "/ingest/knowledge/{record_id}",
    response_model=MemoryIngestRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a knowledge record into memory",
)
async def ingest_knowledge_record(
    record_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    memory_type: MemoryType = Query(default=MemoryType.ORGANIZATIONAL_KNOWLEDGE),
) -> MemoryIngestRead:
    service = MemoryService(session, settings=settings)
    result = await service.ingest_knowledge(
        organization_id=principal.organization_id,
        record_id=record_id,
        actor_user_id=principal.user_id,
        permissions=principal.permissions,
        memory_type=memory_type,
    )
    return _ingest_read(service, result)


@router.post(
    "/ingest/connected-record",
    response_model=MemoryIngestRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a connected application record",
)
async def ingest_connected_record(
    payload: MemoryRecordCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MemoryIngestRead:
    service = MemoryService(session, settings=settings)
    result = await service.create(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
        permissions=principal.permissions,
    )
    return _ingest_read(service, result)


@router.get(
    "/learning/events",
    response_model=list[MemoryLearningEventRead],
    summary="List memory learning events",
)
async def list_learning_events(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    event_type: str | None = Query(default=None, max_length=60),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[MemoryLearningEventRead]:
    service = MemoryService(session, settings=settings)
    events = await service.learning.list_filtered(
        organization_id=principal.organization_id,
        event_type=event_type,
        limit=limit,
        offset=offset,
    )
    return [
        MemoryLearningEventRead.model_validate(service.to_learning_read(item)) for item in events
    ]


@router.post(
    "/learning/events",
    response_model=MemoryLearningEventRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record a memory learning event",
)
async def create_learning_event(
    payload: MemoryLearningEventCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> MemoryLearningEventRead:
    service = MemoryService(session, settings=settings)
    event = await service.add_learning_event(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )
    return MemoryLearningEventRead.model_validate(service.to_learning_read(event))
