"""Layer 10 AI Companion conversation, context and handoff routes."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, Response, status

from app.api.deps import DbSessionDep, PrincipalDep, SettingsDep
from app.companion.service import CompanionService
from app.core.logging import get_request_id
from app.schemas.companion import (
    CompanionConversationCreate,
    CompanionConversationDetail,
    CompanionConversationRead,
    CompanionConversationUpdate,
    CompanionHandoffRead,
    CompanionHandoffRequest,
    CompanionMessageCreate,
)

router = APIRouter(prefix="/companion", tags=["companion"])


@router.post(
    "/conversations",
    response_model=CompanionConversationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a private companion conversation",
)
async def create_companion_conversation(
    payload: CompanionConversationCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CompanionConversationRead:
    service = CompanionService(session, settings)
    conversation = await service.create(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        payload=payload,
    )
    return service.read_conversation(conversation)


@router.get(
    "/conversations",
    response_model=list[CompanionConversationRead],
    summary="List and search the caller's companion conversations",
)
async def list_companion_conversations(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    query: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[CompanionConversationRead]:
    service = CompanionService(session, settings)
    conversations = await service.list(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        query=query,
        limit=limit,
        offset=offset,
    )
    return [service.read_conversation(conversation) for conversation in conversations]


@router.get(
    "/conversations/{conversation_id}",
    response_model=CompanionConversationDetail,
    summary="Read a companion conversation with citations",
)
async def get_companion_conversation(
    conversation_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CompanionConversationDetail:
    return await CompanionService(session, settings).detail(
        organization_id=principal.organization_id,
        conversation_id=conversation_id,
        user_id=principal.user_id,
    )


@router.patch(
    "/conversations/{conversation_id}",
    response_model=CompanionConversationRead,
    summary="Rename a companion conversation",
)
async def update_companion_conversation(
    conversation_id: str,
    payload: CompanionConversationUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CompanionConversationRead:
    service = CompanionService(session, settings)
    conversation = await service.update(
        organization_id=principal.organization_id,
        conversation_id=conversation_id,
        user_id=principal.user_id,
        payload=payload,
    )
    return service.read_conversation(conversation)


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a companion conversation",
)
async def delete_companion_conversation(
    conversation_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> Response:
    await CompanionService(session, settings).delete(
        organization_id=principal.organization_id,
        conversation_id=conversation_id,
        user_id=principal.user_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=CompanionConversationDetail,
    summary="Send a message and retrieve grounded companion assistance",
)
async def send_companion_message(
    conversation_id: str,
    payload: CompanionMessageCreate,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CompanionConversationDetail:
    return await CompanionService(session, settings).send_message(
        organization_id=principal.organization_id,
        conversation_id=conversation_id,
        user_id=principal.user_id,
        permissions=principal.permissions,
        payload=payload,
        request_id=get_request_id() or request.headers.get(settings.request_id_header),
    )


@router.post(
    "/conversations/{conversation_id}/handoff",
    response_model=CompanionHandoffRead,
    status_code=status.HTTP_201_CREATED,
    summary="Hand off a conversation to a task, workforce, investigation, report or approval",
)
async def handoff_companion_conversation(
    conversation_id: str,
    payload: CompanionHandoffRequest,
    request: Request,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> CompanionHandoffRead:
    return await CompanionService(session, settings).handoff(
        organization_id=principal.organization_id,
        conversation_id=conversation_id,
        user_id=principal.user_id,
        permissions=principal.permissions,
        payload=payload,
        request_id=get_request_id() or request.headers.get(settings.request_id_header),
    )
