"""Layer 07 Industrial Copilot API."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy import func, select

from app.api.deps import DbSessionDep, SettingsDep, require_permission
from app.copilot.actions import ACTION_TYPES, SUPPORTED_INTERNAL_TYPES, CopilotActionService
from app.copilot.conversations import CopilotConversationService
from app.copilot.investigation import CopilotInvestigationService
from app.core.errors import NotFoundError
from app.core.logging import get_request_id
from app.llm.registry import provider_status
from app.models.collaboration import Document
from app.models.copilot import CopilotKnowledgeLink
from app.models.industrial import Machine, ProductionLine, SensorReading
from app.models.integration import Connector
from app.models.ml import MLFinding
from app.models.work import Task
from app.repositories.collaboration import DocumentRepository
from app.repositories.copilot import (
    CopilotKnowledgeLinkRepository,
    CopilotRecommendationRepository,
)
from app.schemas.collaboration import ConversationRead, MessageRead
from app.schemas.copilot import (
    CopilotActionCreate,
    CopilotActionDecision,
    CopilotActionRead,
    CopilotActionUpdate,
    CopilotContextRead,
    CopilotConversationCreate,
    CopilotConversationDetail,
    CopilotConversationUpdate,
    CopilotInvestigationCreate,
    CopilotInvestigationRead,
    CopilotKnowledgeRead,
    CopilotMessageCreate,
    CopilotMessageResponse,
    CopilotRecommendationRead,
)
from app.security import Principal
from app.services.collaboration import DocumentService
from app.services.permissions import (
    APPROVAL_DECIDE,
    COPILOT_KNOWLEDGE_MANAGE,
    COPILOT_MANAGE,
    COPILOT_READ,
    COPILOT_USE,
)
from app.services.validation import require_user

router = APIRouter(prefix="/copilot", tags=["copilot"])
CopilotReader = Annotated[Principal, Depends(require_permission(COPILOT_READ))]
CopilotUser = Annotated[Principal, Depends(require_permission(COPILOT_USE))]
CopilotKnowledgeManager = Annotated[
    Principal, Depends(require_permission(COPILOT_KNOWLEDGE_MANAGE))
]
Approver = Annotated[Principal, Depends(require_permission(APPROVAL_DECIDE))]


def _can_manage(principal: Principal) -> bool:
    return COPILOT_MANAGE in principal.permissions


def _can_view_investigation(principal: Principal, user_id: str) -> bool:
    return _can_manage(principal) or principal.user_id == user_id


def _can_view_action(principal: Principal, action: Any) -> bool:
    return (
        _can_manage(principal)
        or principal.user_id == action.created_by_user_id
        or principal.user_id == action.approved_by_user_id
        or (principal.has_permission(APPROVAL_DECIDE) and action.status == "pending_approval")
    )


def _conversation_detail(
    conversation: Any, messages: list[Any], investigations: list[CopilotInvestigationRead]
) -> CopilotConversationDetail:
    base = ConversationRead.model_validate(conversation).model_dump()
    return CopilotConversationDetail.model_validate(
        {
            **base,
            "messages": [MessageRead.model_validate(item).model_dump() for item in messages],
            "investigations": investigations,
        }
    )


@router.post(
    "/conversations",
    response_model=ConversationRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    principal: CopilotUser,
    session: DbSessionDep,
    settings: SettingsDep,
    payload: CopilotConversationCreate,
) -> ConversationRead:
    conversation = await CopilotConversationService(session, settings).create(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        payload=payload,
    )
    await session.commit()
    return ConversationRead.model_validate(conversation)


@router.get("/conversations", response_model=list[ConversationRead])
async def list_conversations(
    principal: CopilotReader,
    session: DbSessionDep,
    settings: SettingsDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ConversationRead]:
    rows = await CopilotConversationService(session, settings).list(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        include_organization=_can_manage(principal),
        limit=limit,
        offset=offset,
    )
    return [ConversationRead.model_validate(row) for row in rows]


@router.get("/conversations/{conversation_id}", response_model=CopilotConversationDetail)
async def get_conversation(
    conversation_id: str,
    principal: CopilotReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CopilotConversationDetail:
    data = await CopilotConversationService(session, settings).detail(
        organization_id=principal.organization_id,
        conversation_id=conversation_id,
        user_id=principal.user_id,
        permissions=principal.permissions,
    )
    return _conversation_detail(data["conversation"], data["messages"], data["investigations"])


@router.patch("/conversations/{conversation_id}", response_model=ConversationRead)
async def update_conversation(
    conversation_id: str,
    payload: CopilotConversationUpdate,
    principal: CopilotUser,
    session: DbSessionDep,
    settings: SettingsDep,
) -> ConversationRead:
    conversation = await CopilotConversationService(session, settings).update(
        organization_id=principal.organization_id,
        conversation_id=conversation_id,
        user_id=principal.user_id,
        permissions=principal.permissions,
        payload=payload,
    )
    await session.commit()
    return ConversationRead.model_validate(conversation)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=CopilotMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def send_message(
    conversation_id: str,
    payload: CopilotMessageCreate,
    principal: CopilotUser,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CopilotMessageResponse:
    data = await CopilotConversationService(session, settings).send_message(
        organization_id=principal.organization_id,
        conversation_id=conversation_id,
        user_id=principal.user_id,
        permissions=principal.permissions,
        payload=payload,
        request_id=get_request_id(),
    )
    await session.commit()
    return CopilotMessageResponse.model_validate(data)


@router.post(
    "/investigations",
    response_model=CopilotInvestigationRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_investigation(
    payload: CopilotInvestigationCreate,
    principal: CopilotUser,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CopilotInvestigationRead:
    conversation = None
    service = CopilotConversationService(session, settings)
    if payload.conversation_id:
        conversation = await service.get(
            organization_id=principal.organization_id,
            conversation_id=payload.conversation_id,
            user_id=principal.user_id,
            permissions=principal.permissions,
        )
    result = await CopilotInvestigationService(session, settings).investigate(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        question=payload.question,
        permissions=principal.permissions,
        conversation=conversation,
        asset_id=payload.asset_id,
        production_line_id=payload.production_line_id,
        start=payload.time_start,
        end=payload.time_end,
        request_id=get_request_id(),
    )
    await session.commit()
    return CopilotInvestigationRead.model_validate(result.as_dict())


@router.get("/investigations", response_model=list[CopilotInvestigationRead])
async def list_investigations(
    principal: CopilotReader,
    session: DbSessionDep,
    settings: SettingsDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[CopilotInvestigationRead]:
    service = CopilotInvestigationService(session, settings)
    records = await service.list(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        include_organization=_can_manage(principal),
        limit=limit,
        offset=offset,
    )
    result = []
    for record in records:
        data = await service.result_for(
            organization_id=principal.organization_id,
            investigation_id=record.id,
            permissions=principal.permissions,
        )
        result.append(CopilotInvestigationRead.model_validate(data.as_dict()))
    return result


@router.get("/investigations/{investigation_id}", response_model=CopilotInvestigationRead)
async def get_investigation(
    investigation_id: str,
    principal: CopilotReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CopilotInvestigationRead:
    service = CopilotInvestigationService(session, settings)
    record = await service.get(
        organization_id=principal.organization_id, investigation_id=investigation_id
    )
    if not _can_view_investigation(principal, record.user_id):
        raise NotFoundError("The investigation was not found.")
    result = await service.result_for(
        organization_id=principal.organization_id,
        investigation_id=investigation_id,
        permissions=principal.permissions,
    )
    return CopilotInvestigationRead.model_validate(result.as_dict())


@router.get("/recommendations", response_model=list[CopilotRecommendationRead])
async def list_recommendations(
    principal: CopilotReader,
    session: DbSessionDep,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[CopilotRecommendationRead]:
    repo = CopilotRecommendationRepository(session)
    if _can_manage(principal):
        records = await repo.list_for_organization(
            organization_id=principal.organization_id, limit=limit, offset=offset
        )
    else:
        records = await repo.list_for_user(
            organization_id=principal.organization_id,
            user_id=principal.user_id,
            status=status_filter,
            limit=limit,
            offset=offset,
        )
    return [CopilotRecommendationRead.model_validate(item) for item in records]


@router.post(
    "/actions",
    response_model=CopilotActionRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_action(
    payload: CopilotActionCreate,
    principal: CopilotUser,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CopilotActionRead:
    action = await CopilotActionService(session, settings).create(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        payload=payload,
        permissions=principal.permissions,
        request_id=get_request_id(),
    )
    await session.commit()
    return CopilotActionRead.model_validate(action)


@router.get("/actions", response_model=list[CopilotActionRead])
async def list_actions(
    principal: CopilotReader,
    session: DbSessionDep,
    settings: SettingsDep,
    action_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[CopilotActionRead]:
    rows = await CopilotActionService(session, settings).list(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        include_organization=_can_manage(principal),
        include_pending_approvals=principal.has_permission(APPROVAL_DECIDE),
        status=action_status,
        limit=limit,
        offset=offset,
    )
    return [CopilotActionRead.model_validate(row) for row in rows]


@router.get("/actions/{action_id}", response_model=CopilotActionRead)
async def get_action(
    action_id: str,
    principal: CopilotReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CopilotActionRead:
    action = await CopilotActionService(session, settings).get(
        organization_id=principal.organization_id, action_id=action_id
    )
    if not _can_view_action(principal, action):
        raise NotFoundError("The Copilot action was not found.")
    return CopilotActionRead.model_validate(action)


@router.patch("/actions/{action_id}", response_model=CopilotActionRead)
async def update_action(
    action_id: str,
    payload: CopilotActionUpdate,
    principal: CopilotUser,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CopilotActionRead:
    action = await CopilotActionService(session, settings).update(
        organization_id=principal.organization_id,
        action_id=action_id,
        user_id=principal.user_id,
        payload=payload,
        permissions=principal.permissions,
        request_id=get_request_id(),
    )
    await session.commit()
    return CopilotActionRead.model_validate(action)


@router.post("/actions/{action_id}/submit", response_model=CopilotActionRead)
async def submit_action(
    action_id: str,
    principal: CopilotUser,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CopilotActionRead:
    action = await CopilotActionService(session, settings).submit(
        organization_id=principal.organization_id,
        action_id=action_id,
        user_id=principal.user_id,
        permissions=principal.permissions,
        request_id=get_request_id(),
    )
    await session.commit()
    return CopilotActionRead.model_validate(action)


@router.post("/actions/{action_id}/approve", response_model=CopilotActionRead)
async def approve_action(
    action_id: str,
    payload: CopilotActionDecision,
    principal: Approver,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CopilotActionRead:
    action = await CopilotActionService(session, settings).decide(
        organization_id=principal.organization_id,
        action_id=action_id,
        user_id=principal.user_id,
        approve=payload.approve,
        note=payload.note,
        permissions=principal.permissions,
        request_id=get_request_id(),
    )
    await session.commit()
    return CopilotActionRead.model_validate(action)


@router.post("/actions/{action_id}/execute", response_model=CopilotActionRead)
async def execute_action(
    action_id: str,
    principal: CopilotUser,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CopilotActionRead:
    action = await CopilotActionService(session, settings).execute(
        organization_id=principal.organization_id,
        action_id=action_id,
        user_id=principal.user_id,
        permissions=principal.permissions,
        request_id=get_request_id(),
    )
    await session.commit()
    return CopilotActionRead.model_validate(action)


@router.post(
    "/knowledge",
    response_model=CopilotKnowledgeRead,
    status_code=status.HTTP_201_CREATED,
)
async def upload_knowledge(
    principal: CopilotKnowledgeManager,
    session: DbSessionDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File()],
    title: Annotated[str | None, Form(max_length=255)] = None,
    asset_id: Annotated[str | None, Form()] = None,
    document_kind: Annotated[str, Form(max_length=60)] = "manual",
    source_page: Annotated[int | None, Form()] = None,
) -> CopilotKnowledgeRead:
    await require_user(
        session, organization_id=principal.organization_id, user_id=principal.user_id
    )
    if asset_id:
        machine = await session.execute(
            select(Machine).where(
                Machine.id == asset_id,
                Machine.organization_id == principal.organization_id,
            )
        )
        if machine.scalar_one_or_none() is None:
            raise NotFoundError("The requested machine was not found.")
    data = await file.read()
    document = await DocumentService(session, settings=settings).upload(
        organization_id=principal.organization_id,
        data=data,
        filename=file.filename or "knowledge.txt",
        content_type=file.content_type,
        title=title,
        document_type="copilot_knowledge",
        work_item_id=None,
        task_id=None,
        uploaded_by_user_id=principal.user_id,
    )
    link = await CopilotKnowledgeLinkRepository(session).add(
        CopilotKnowledgeLink(
            organization_id=principal.organization_id,
            document_id=document.id,
            asset_id=asset_id,
            document_kind=document_kind,
            source_page=source_page,
        )
    )
    await session.commit()
    return _knowledge_read(document, link)


@router.get("/knowledge", response_model=list[CopilotKnowledgeRead])
async def list_knowledge(
    principal: CopilotReader,
    session: DbSessionDep,
) -> list[CopilotKnowledgeRead]:
    documents = await DocumentRepository(session).search(
        organization_id=principal.organization_id,
        document_type="copilot_knowledge",
        limit=100,
    )
    links = CopilotKnowledgeLinkRepository(session)
    result = []
    for document in documents:
        rows = await links.list_for_document(
            organization_id=principal.organization_id, document_id=document.id
        )
        result.append(_knowledge_read(document, rows[0] if rows else None))
    return result


@router.delete("/knowledge/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_knowledge(
    document_id: str,
    principal: CopilotKnowledgeManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> None:
    document = await DocumentRepository(session).get(
        organization_id=principal.organization_id, entity_id=document_id
    )
    if document is None or document.document_type != "copilot_knowledge":
        raise NotFoundError("The Copilot knowledge source was not found.")
    await DocumentService(session, settings=settings).delete(
        organization_id=principal.organization_id, document_id=document_id
    )
    await session.commit()


@router.get("/context", response_model=CopilotContextRead)
async def copilot_context(
    principal: CopilotReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CopilotContextRead:
    machines = list(
        (
            await session.execute(
                select(Machine, ProductionLine)
                .outerjoin(ProductionLine, ProductionLine.id == Machine.production_line_id)
                .where(
                    Machine.organization_id == principal.organization_id,
                    Machine.is_active.is_(True),
                )
                .order_by(Machine.code)
                .limit(200)
            )
        ).all()
    )
    lines = list(
        (
            await session.execute(
                select(ProductionLine)
                .where(
                    ProductionLine.organization_id == principal.organization_id,
                    ProductionLine.is_active.is_(True),
                )
                .order_by(ProductionLine.code)
                .limit(200)
            )
        ).scalars()
    )

    async def count(model: Any, *conditions: Any) -> int:
        stmt = select(func.count()).select_from(model).where(*conditions)
        return int((await session.execute(stmt)).scalar_one())

    readings = await count(
        SensorReading, SensorReading.organization_id == principal.organization_id
    )
    findings = await count(MLFinding, MLFinding.organization_id == principal.organization_id)
    documents = await count(
        Document,
        Document.organization_id == principal.organization_id,
        Document.deleted_at.is_(None),
        Document.document_type == "copilot_knowledge",
    )
    maintenance = await count(
        Task,
        Task.organization_id == principal.organization_id,
        Task.deleted_at.is_(None),
    )
    canary = await count(
        Connector,
        Connector.organization_id == principal.organization_id,
        Connector.is_active.is_(True),
    )
    synthetic = await count(
        SensorReading,
        SensorReading.organization_id == principal.organization_id,
        SensorReading.data_origin == "SIMULATED",
    )
    source_rows = [
        ("historian", readings, "sensor_readings"),
        ("ml_findings", findings, "ml_findings"),
        ("documents", documents, "documents"),
        ("maintenance", maintenance, "tasks"),
        ("canary", canary, "connectors"),
    ]
    return CopilotContextRead(
        assets=[
            {
                "id": machine.id,
                "code": machine.code,
                "name": machine.name,
                "machine_type": machine.machine_type,
                "status": machine.status.value
                if hasattr(machine.status, "value")
                else str(machine.status),
                "production_line_id": machine.production_line_id,
                "production_line_code": line.code if line else None,
            }
            for machine, line in machines
        ],
        production_lines=[
            {"id": line.id, "code": line.code, "name": line.name, "site": line.site}
            for line in lines
        ],
        sources=[
            {
                "source": source,
                "count": count_value,
                "status": "available" if count_value else "no_data",
                "table": table,
            }
            for source, count_value, table in source_rows
        ],
        capabilities={
            "action_types": sorted(ACTION_TYPES),
            "supported_internal_types": sorted(SUPPORTED_INTERNAL_TYPES),
            "unsupported_external_types": ["email_draft", "teams_message"],
            "max_window_days": settings.copilot_max_window_days,
            "shift_hours": settings.copilot_shift_hours,
            "requires_approval": True,
        },
        llm_configured=any(provider_status(settings).values()),
        synthetic_data_present=synthetic > 0,
    )


def _knowledge_read(document: Document, link: CopilotKnowledgeLink | None) -> CopilotKnowledgeRead:
    metadata = document.metadata_json or {}
    return CopilotKnowledgeRead(
        id=document.id,
        title=document.title,
        document_type=document.document_type,
        mime_type=document.mime_type,
        size_bytes=document.size_bytes,
        status=document.status.value if hasattr(document.status, "value") else str(document.status),
        asset_id=link.asset_id if link else None,
        source_page=link.source_page if link else None,
        extraction_status=metadata.get("extraction_status"),
        searchable=bool(metadata.get("searchable")),
        created_at=document.created_at,
        updated_at=document.updated_at,
    )
