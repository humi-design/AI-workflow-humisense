"""Connector, account and source-event routes."""

from __future__ import annotations

from fastapi import APIRouter, Query, status

from app.api.deps import DbSessionDep, PrincipalDep
from app.schemas.integration import (
    ConnectedAccountCreate,
    ConnectedAccountRead,
    ConnectorCreate,
    ConnectorRead,
    SourceEventCreate,
    SourceEventRead,
    SourceEventWorkItemCreate,
)
from app.schemas.work import WorkItemRead
from app.services.integration import IntegrationService

router = APIRouter(tags=["integrations"])


@router.post(
    "/connectors",
    response_model=ConnectorRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a connector",
)
async def create_connector(
    payload: ConnectorCreate, principal: PrincipalDep, session: DbSessionDep
) -> ConnectorRead:
    connector = await IntegrationService(session).create_connector(
        organization_id=principal.organization_id, payload=payload
    )
    return ConnectorRead.model_validate(connector)


@router.get("/connectors", response_model=list[ConnectorRead], summary="List connectors")
async def list_connectors(
    principal: PrincipalDep,
    session: DbSessionDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ConnectorRead]:
    connectors = await IntegrationService(session).list_connectors(
        organization_id=principal.organization_id, limit=limit, offset=offset
    )
    return [ConnectorRead.model_validate(item) for item in connectors]


@router.get(
    "/connectors/{connector_id}", response_model=ConnectorRead, summary="Get a connector"
)
async def get_connector(
    connector_id: str, principal: PrincipalDep, session: DbSessionDep
) -> ConnectorRead:
    connector = await IntegrationService(session).get_connector(
        organization_id=principal.organization_id, connector_id=connector_id
    )
    return ConnectorRead.model_validate(connector)


@router.post(
    "/connected-accounts",
    response_model=ConnectedAccountRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a connected account",
)
async def create_connected_account(
    payload: ConnectedAccountCreate, principal: PrincipalDep, session: DbSessionDep
) -> ConnectedAccountRead:
    account = await IntegrationService(session).create_account(
        organization_id=principal.organization_id, payload=payload
    )
    return ConnectedAccountRead.model_validate(account)


@router.get(
    "/connected-accounts",
    response_model=list[ConnectedAccountRead],
    summary="List connected accounts",
)
async def list_connected_accounts(
    principal: PrincipalDep,
    session: DbSessionDep,
    connector_id: str | None = None,
) -> list[ConnectedAccountRead]:
    accounts = await IntegrationService(session).list_accounts(
        organization_id=principal.organization_id, connector_id=connector_id
    )
    return [ConnectedAccountRead.model_validate(item) for item in accounts]


@router.post(
    "/source-events",
    response_model=SourceEventRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a source event (idempotent)",
)
async def ingest_source_event(
    payload: SourceEventCreate, principal: PrincipalDep, session: DbSessionDep
) -> SourceEventRead:
    event = await IntegrationService(session).ingest_event(
        organization_id=principal.organization_id, payload=payload
    )
    return SourceEventRead.model_validate(event)


@router.get(
    "/source-events", response_model=list[SourceEventRead], summary="List source events"
)
async def list_source_events(
    principal: PrincipalDep,
    session: DbSessionDep,
    source: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[SourceEventRead]:
    events = await IntegrationService(session).list_events(
        organization_id=principal.organization_id,
        source=source,
        limit=limit,
        offset=offset,
    )
    return [SourceEventRead.model_validate(item) for item in events]


@router.get(
    "/source-events/{event_id}",
    response_model=SourceEventRead,
    summary="Get a source event",
)
async def get_source_event(
    event_id: str, principal: PrincipalDep, session: DbSessionDep
) -> SourceEventRead:
    event = await IntegrationService(session).get_event(
        organization_id=principal.organization_id, event_id=event_id
    )
    return SourceEventRead.model_validate(event)


@router.post(
    "/source-events/{event_id}/work-item",
    response_model=WorkItemRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a work item from a source event",
)
async def create_work_item_from_event(
    event_id: str,
    payload: SourceEventWorkItemCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> WorkItemRead:
    work_item = await IntegrationService(session).create_work_item_from_event(
        organization_id=principal.organization_id,
        event_id=event_id,
        payload=payload,
    )
    return WorkItemRead.model_validate(work_item)
