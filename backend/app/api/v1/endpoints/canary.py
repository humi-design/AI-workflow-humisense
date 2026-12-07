"""Canary Labs historian integration routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import (
    ConnectorRegistryDep,
    DbSessionDep,
    SettingsDep,
    require_permission,
)
from app.core.errors import NotFoundError
from app.core.logging import get_request_id
from app.schemas.canary import (
    CanaryAggregatesRead,
    CanaryAssetRead,
    CanaryAutoMapRead,
    CanaryConnectionCreate,
    CanaryConnectionRead,
    CanaryConnectionSummary,
    CanaryDataQuery,
    CanaryDataRead,
    CanaryDiscoveryRead,
    CanaryHealthRead,
    CanaryLatestQuery,
    CanaryLatestRead,
    CanaryLiveRead,
    CanaryLiveStart,
    CanaryMappingHistoryRead,
    CanaryNodeRead,
    CanaryOverviewRead,
    CanaryPropertiesRead,
    CanaryQualityRead,
    CanarySelectionRead,
    CanarySyncRead,
    CanarySyncSettings,
    CanarySyncStateRead,
    CanaryTagMappingUpdate,
    CanaryTagPage,
    CanaryTagRead,
    CanaryTagSelection,
    CanaryTestRead,
)
from app.security.context import Principal
from app.services.canary import CanaryService
from app.services.permissions import CONNECTOR_MANAGE, CONNECTOR_READ

router = APIRouter(prefix="/canary", tags=["canary"])

CanaryReadDep = Annotated[Principal, Depends(require_permission(CONNECTOR_READ))]
CanaryManageDep = Annotated[Principal, Depends(require_permission(CONNECTOR_MANAGE))]


@router.post(
    "/connections",
    response_model=CanaryConnectionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a Canary connection",
)
async def create_connection(
    payload: CanaryConnectionCreate,
    principal: CanaryManageDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanaryConnectionRead:
    return await CanaryService(session, settings=settings, registry=registry).create_connection(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )


@router.get(
    "/overview",
    response_model=CanaryOverviewRead,
    summary="Get the Canary integration overview",
)
async def get_overview(
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanaryOverviewRead:
    return await CanaryService(session, settings=settings, registry=registry).overview(
        organization_id=principal.organization_id
    )


@router.get(
    "/connections",
    response_model=list[CanaryConnectionSummary],
    summary="List Canary connections",
)
async def list_connections(
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[CanaryConnectionSummary]:
    return await CanaryService(session, settings=settings, registry=registry).list_connections(
        organization_id=principal.organization_id, limit=limit, offset=offset
    )


@router.get(
    "/connections/{connector_id}",
    response_model=CanaryConnectionRead,
    summary="Get a Canary connection",
)
async def get_connection(
    connector_id: str,
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanaryConnectionRead:
    return await CanaryService(session, settings=settings, registry=registry).get_connection(
        organization_id=principal.organization_id, connector_id=connector_id
    )


@router.post(
    "/connections/{connector_id}/test",
    response_model=CanaryTestRead,
    summary="Test Canary authentication, reachability and license",
)
async def test_connection(
    connector_id: str,
    principal: CanaryManageDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanaryTestRead:
    return await CanaryService(session, settings=settings, registry=registry).test_connection(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )


@router.get(
    "/connections/{connector_id}/health",
    response_model=CanaryHealthRead,
    summary="Get the latest Canary health check",
)
async def get_health(
    connector_id: str,
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanaryHealthRead:
    return await CanaryService(session, settings=settings, registry=registry).health(
        organization_id=principal.organization_id, connector_id=connector_id
    )


@router.get(
    "/connections/{connector_id}/health/history",
    response_model=list[CanaryHealthRead],
    summary="List Canary health checks",
)
async def get_health_history(
    connector_id: str,
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[CanaryHealthRead]:
    return await CanaryService(session, settings=settings, registry=registry).health_history(
        organization_id=principal.organization_id, connector_id=connector_id, limit=limit
    )


@router.post(
    "/connections/{connector_id}/discover",
    response_model=CanaryDiscoveryRead,
    summary="Discover Canary views, nodes, assets and tags",
)
async def discover(
    connector_id: str,
    principal: CanaryManageDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanaryDiscoveryRead:
    return await CanaryService(session, settings=settings, registry=registry).discover(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )


@router.get(
    "/connections/{connector_id}/nodes",
    response_model=CanaryNodeRead,
    summary="Browse one level of the Canary tag hierarchy",
)
async def browse_nodes(
    connector_id: str,
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
    path: str = Query(default="", max_length=1000),
) -> CanaryNodeRead:
    return await CanaryService(session, settings=settings, registry=registry).browse_nodes(
        organization_id=principal.organization_id, connector_id=connector_id, path=path
    )


@router.get(
    "/connections/{connector_id}/assets",
    response_model=list[CanaryAssetRead],
    summary="List discovered Canary assets",
)
async def list_assets(
    connector_id: str,
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> list[CanaryAssetRead]:
    return await CanaryService(session, settings=settings, registry=registry).list_assets(
        organization_id=principal.organization_id, connector_id=connector_id
    )


@router.get(
    "/connections/{connector_id}/tags",
    response_model=CanaryTagPage,
    summary="List discovered Canary tags",
)
async def list_tags(
    connector_id: str,
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
    selected: bool | None = None,
    search: str | None = Query(default=None, max_length=255),
    machine_id: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> CanaryTagPage:
    return await CanaryService(session, settings=settings, registry=registry).list_tags(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        selected=selected,
        search=search,
        machine_id=machine_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/connections/{connector_id}/tags/select",
    response_model=CanarySelectionRead,
    summary="Select or deselect discovered tags",
)
async def select_tags(
    connector_id: str,
    payload: CanaryTagSelection,
    principal: CanaryManageDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanarySelectionRead:
    updated = await CanaryService(session, settings=settings, registry=registry).select_tags(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        payload=payload,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )
    return CanarySelectionRead(updated=updated)


@router.patch(
    "/connections/{connector_id}/tags/{tag_id}/mapping",
    response_model=CanaryTagRead,
    summary="Map a Canary tag to a machine or production line",
)
async def update_mapping(
    connector_id: str,
    tag_id: str,
    payload: CanaryTagMappingUpdate,
    principal: CanaryManageDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanaryTagRead:
    return await CanaryService(session, settings=settings, registry=registry).update_mapping(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        tag_id=tag_id,
        payload=payload,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )


@router.post(
    "/connections/{connector_id}/mapping/auto",
    response_model=CanaryAutoMapRead,
    summary="Suggest mappings from tag paths to machine codes",
)
async def auto_map(
    connector_id: str,
    principal: CanaryManageDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanaryAutoMapRead:
    result = await CanaryService(session, settings=settings, registry=registry).auto_map(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )
    return CanaryAutoMapRead(**result)


@router.get(
    "/tags/{tag_id}/mapping-history",
    response_model=list[CanaryMappingHistoryRead],
    summary="List mapping changes for a Canary tag",
)
async def mapping_history(
    tag_id: str,
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> list[CanaryMappingHistoryRead]:
    return await CanaryService(session, settings=settings, registry=registry).mapping_history(
        organization_id=principal.organization_id, tag_id=tag_id
    )


@router.get(
    "/connections/{connector_id}/properties",
    response_model=CanaryPropertiesRead,
    summary="Get Canary tag properties",
)
async def get_properties(
    connector_id: str,
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
    tags: list[str] = Query(default_factory=list),
) -> CanaryPropertiesRead:
    return await CanaryService(session, settings=settings, registry=registry).get_properties(
        organization_id=principal.organization_id, connector_id=connector_id, tags=tags
    )


@router.get(
    "/connections/{connector_id}/qualities",
    response_model=CanaryQualityRead,
    summary="Translate Canary quality codes",
)
async def get_qualities(
    connector_id: str,
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
    codes: list[int] = Query(default_factory=list),
) -> CanaryQualityRead:
    return await CanaryService(session, settings=settings, registry=registry).get_qualities(
        organization_id=principal.organization_id, connector_id=connector_id, codes=codes
    )


@router.get(
    "/connections/{connector_id}/aggregates",
    response_model=CanaryAggregatesRead,
    summary="List Canary aggregates",
)
async def get_aggregates(
    connector_id: str,
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanaryAggregatesRead:
    return await CanaryService(session, settings=settings, registry=registry).get_aggregates(
        organization_id=principal.organization_id, connector_id=connector_id
    )


@router.post(
    "/connections/{connector_id}/preview",
    response_model=CanaryDataRead,
    summary="Preview bounded Canary historical or aggregate data",
)
async def preview_data(
    connector_id: str,
    payload: CanaryDataQuery,
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanaryDataRead:
    return await CanaryService(session, settings=settings, registry=registry).get_data(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        query=payload,
    )


@router.post(
    "/connections/{connector_id}/latest",
    response_model=CanaryLatestRead,
    summary="Read the latest Canary values",
)
async def latest_data(
    connector_id: str,
    payload: CanaryLatestQuery,
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanaryLatestRead:
    return await CanaryService(session, settings=settings, registry=registry).get_latest(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        tags=payload.tags,
    )


@router.post(
    "/connections/{connector_id}/live/start",
    response_model=CanaryLiveRead,
    summary="Start a Canary live-data context",
)
async def start_live(
    connector_id: str,
    payload: CanaryLiveStart,
    principal: CanaryManageDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanaryLiveRead:
    return await CanaryService(session, settings=settings, registry=registry).start_live(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        payload=payload,
    )


@router.post(
    "/connections/{connector_id}/live/poll",
    response_model=CanaryLiveRead,
    summary="Poll a Canary live-data context",
)
async def poll_live(
    connector_id: str,
    principal: CanaryManageDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanaryLiveRead:
    return await CanaryService(session, settings=settings, registry=registry).poll_live(
        organization_id=principal.organization_id, connector_id=connector_id
    )


@router.post(
    "/connections/{connector_id}/live/stop",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Stop a Canary live-data context",
)
async def stop_live(
    connector_id: str,
    principal: CanaryManageDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> None:
    await CanaryService(session, settings=settings, registry=registry).stop_live(
        organization_id=principal.organization_id, connector_id=connector_id
    )


@router.get(
    "/connections/{connector_id}/sync",
    response_model=CanarySyncStateRead,
    summary="Get Canary synchronization state",
)
async def get_sync_state(
    connector_id: str,
    principal: CanaryReadDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanarySyncStateRead:
    connection = await CanaryService(session, settings=settings, registry=registry).get_connection(
        organization_id=principal.organization_id, connector_id=connector_id
    )
    if connection.sync_state is None:
        raise NotFoundError("The Canary synchronization state was not found.")
    return connection.sync_state


@router.patch(
    "/connections/{connector_id}/sync",
    response_model=CanarySyncStateRead,
    summary="Update Canary synchronization settings",
)
async def update_sync_state(
    connector_id: str,
    payload: CanarySyncSettings,
    principal: CanaryManageDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanarySyncStateRead:
    return await CanaryService(session, settings=settings, registry=registry).update_sync_settings(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        payload=payload,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )


@router.post(
    "/connections/{connector_id}/sync/pause",
    response_model=CanarySyncStateRead,
    summary="Pause Canary synchronization",
)
async def pause_sync(
    connector_id: str,
    principal: CanaryManageDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanarySyncStateRead:
    return await CanaryService(session, settings=settings, registry=registry).pause_sync(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        paused=True,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )


@router.post(
    "/connections/{connector_id}/sync/resume",
    response_model=CanarySyncStateRead,
    summary="Resume Canary synchronization",
)
async def resume_sync(
    connector_id: str,
    principal: CanaryManageDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> CanarySyncStateRead:
    return await CanaryService(session, settings=settings, registry=registry).pause_sync(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        paused=False,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )


@router.post(
    "/connections/{connector_id}/sync/run",
    response_model=CanarySyncRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Run a bounded Canary synchronization",
)
async def run_sync(
    connector_id: str,
    principal: CanaryManageDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
    start_time: str | None = Query(default=None, max_length=80),
    end_time: str | None = Query(default=None, max_length=80),
) -> CanarySyncRead:
    return await CanaryService(session, settings=settings, registry=registry).sync(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        start_time=start_time,
        end_time=end_time,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )
