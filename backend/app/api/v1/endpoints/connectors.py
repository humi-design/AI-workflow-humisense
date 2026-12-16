"""Connector lifecycle, ingestion, health and quarantine routes."""

from __future__ import annotations

from fastapi import APIRouter, File, Query, UploadFile, status

from app.api.deps import (
    ConnectorRegistryDep,
    DbSessionDep,
    PrincipalDep,
    SettingsDep,
)
from app.connectors.config import CsvConnectorConfig
from app.core.errors import (
    BadRequestError,
    NotImplementedFeatureError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)
from app.core.logging import get_request_id
from app.models.enums import (
    ConnectorDeliveryStatus,
    ConnectorQuarantineStatus,
    ConnectorRunType,
)
from app.schemas.connectors import (
    ConnectorCatalogRead,
    ConnectorDeliveryRead,
    ConnectorHealthRead,
    ConnectorIngestResult,
    ConnectorQuarantineRead,
    ConnectorQuarantineResolve,
    ConnectorRunRead,
    ConnectorTestRead,
    WebhookSecretUpdate,
)
from app.schemas.integration import ConnectorCreate, ConnectorRead, ConnectorUpdate
from app.services.connectors import ConnectorService
from app.services.ingestion import ConnectorIngestionService
from app.services.operations import AuditService

router = APIRouter(tags=["connectors"])

CSV_MEDIA_TYPES = {
    "text/csv",
    "text/plain",
    "application/csv",
    "application/vnd.ms-excel",
    "application/octet-stream",
}


@router.get(
    "/connectors/catalog",
    response_model=list[ConnectorCatalogRead],
    summary="List supported connector definitions",
)
async def connector_catalog(registry: ConnectorRegistryDep) -> list[ConnectorCatalogRead]:
    return [
        ConnectorCatalogRead.model_validate(definition.info()) for definition in registry.catalog()
    ]


@router.post(
    "/connectors",
    response_model=ConnectorRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a connector",
)
async def create_connector(
    payload: ConnectorCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> ConnectorRead:
    service = ConnectorService(session, settings=settings, registry=registry)
    connector = await service.create_connector(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )
    return service.to_read(connector)


@router.get("/connectors", response_model=list[ConnectorRead], summary="List connectors")
async def list_connectors(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ConnectorRead]:
    service = ConnectorService(session, settings=settings, registry=registry)
    connectors = await service.list_connectors(
        organization_id=principal.organization_id, limit=limit, offset=offset
    )
    return [service.to_read(connector) for connector in connectors]


@router.get(
    "/connectors/{connector_id}",
    response_model=ConnectorRead,
    summary="Get a connector",
)
async def get_connector(
    connector_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> ConnectorRead:
    service = ConnectorService(session, settings=settings, registry=registry)
    connector = await service.get_connector(
        organization_id=principal.organization_id, connector_id=connector_id
    )
    return service.to_read(connector)


@router.patch(
    "/connectors/{connector_id}",
    response_model=ConnectorRead,
    summary="Update a connector",
)
async def update_connector(
    connector_id: str,
    payload: ConnectorUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> ConnectorRead:
    service = ConnectorService(session, settings=settings, registry=registry)
    connector = await service.update_connector(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        payload=payload,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )
    return service.to_read(connector)


@router.post(
    "/connectors/{connector_id}/connect",
    response_model=ConnectorRead,
    summary="Connect and authenticate a connector",
)
async def connect_connector(
    connector_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> ConnectorRead:
    service = ConnectorService(session, settings=settings, registry=registry)
    connector = await service.connect(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )
    return service.to_read(connector)


@router.post(
    "/connectors/{connector_id}/disconnect",
    response_model=ConnectorRead,
    summary="Disconnect a connector",
)
async def disconnect_connector(
    connector_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> ConnectorRead:
    service = ConnectorService(session, settings=settings, registry=registry)
    connector = await service.disconnect(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )
    return service.to_read(connector)


@router.post(
    "/connectors/{connector_id}/test",
    response_model=ConnectorTestRead,
    summary="Authenticate and health-check a connector",
)
async def test_connector(
    connector_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> ConnectorTestRead:
    result = await ConnectorService(session, settings=settings, registry=registry).test_connection(
        organization_id=principal.organization_id, connector_id=connector_id
    )
    await AuditService(session).record(
        organization_id=principal.organization_id,
        action="connector.tested",
        entity_type="connector",
        entity_id=connector_id,
        actor_user_id=principal.user_id,
        after={"authenticated": result.authenticated, "healthy": result.healthy},
        request_id=get_request_id(),
    )
    return result


@router.post(
    "/connectors/{connector_id}/webhook-secret",
    response_model=ConnectorRead,
    summary="Rotate a webhook signing secret",
)
async def rotate_webhook_secret(
    connector_id: str,
    payload: WebhookSecretUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> ConnectorRead:
    service = ConnectorService(session, settings=settings, registry=registry)
    connector = await service.rotate_webhook_secret(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        webhook_secret=payload.webhook_secret,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )
    return service.to_read(connector)


@router.post(
    "/connectors/{connector_id}/csv",
    response_model=ConnectorIngestResult,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload CSV records to a CSV connector",
)
async def upload_csv(
    connector_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
    file: UploadFile = File(...),
) -> ConnectorIngestResult:
    service = ConnectorService(session, settings=settings, registry=registry)
    connector = await service.get_connector(
        organization_id=principal.organization_id, connector_id=connector_id
    )
    definition = service.definition_for(connector)
    if not definition.operational or definition.key != "csv":
        raise BadRequestError("This connector does not accept CSV uploads.")
    if connector.status.value != "active":
        raise BadRequestError("Connect the connector before uploading records.")
    if file.content_type not in CSV_MEDIA_TYPES:
        raise UnsupportedMediaTypeError("Upload a CSV file with a text/csv media type.")
    config = CsvConnectorConfig.model_validate(connector.config)
    data = await file.read(config.max_bytes + 1)
    if len(data) > config.max_bytes:
        raise PayloadTooLargeError(
            f"The CSV file exceeds the {config.max_bytes} byte connector limit."
        )
    context = service.build_context(connector)
    records = await definition.receive(context, data, {})
    return await ConnectorIngestionService(
        session, settings=settings, registry=registry
    ).ingest_records(
        connector=connector,
        definition=definition,
        records=records,
        run_type=ConnectorRunType.CSV_UPLOAD,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )


@router.post(
    "/connectors/{connector_id}/sync",
    response_model=ConnectorIngestResult,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Poll a connector and ingest its records",
)
async def synchronize_connector(
    connector_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> ConnectorIngestResult:
    service = ConnectorService(session, settings=settings, registry=registry)
    connector = await service.get_connector(
        organization_id=principal.organization_id, connector_id=connector_id
    )
    definition = service.definition_for(connector)
    if not definition.operational:
        raise NotImplementedFeatureError(
            f"{definition.display_name} is prepared but not operational yet."
        )
    context = service.build_context(connector)
    cursor = connector.last_synced_at.isoformat() if connector.last_synced_at else None
    result = await definition.synchronize(context, cursor=cursor)
    if not result.records:
        raise BadRequestError("The connector returned no records.")
    return await ConnectorIngestionService(
        session, settings=settings, registry=registry
    ).ingest_records(
        connector=connector,
        definition=definition,
        records=result.records,
        run_type=ConnectorRunType.POLL,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )


@router.get(
    "/connectors/{connector_id}/health",
    response_model=ConnectorHealthRead,
    summary="Get connector health",
)
async def connector_health(
    connector_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> ConnectorHealthRead:
    return await ConnectorService(session, settings=settings, registry=registry).health(
        organization_id=principal.organization_id, connector_id=connector_id
    )


@router.get(
    "/connectors/{connector_id}/runs",
    response_model=list[ConnectorRunRead],
    summary="List connector runs",
)
async def list_connector_runs(
    connector_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ConnectorRunRead]:
    service = ConnectorService(session, settings=settings, registry=registry)
    await service.get_connector(
        organization_id=principal.organization_id, connector_id=connector_id
    )
    runs = await ConnectorIngestionService(
        session, settings=settings, registry=registry
    ).runs.list_for_connector(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        limit=limit,
        offset=offset,
    )
    return [ConnectorRunRead.model_validate(run) for run in runs]


@router.get(
    "/connectors/{connector_id}/deliveries",
    response_model=list[ConnectorDeliveryRead],
    summary="List connector deliveries",
)
async def list_connector_deliveries(
    connector_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
    status_filter: ConnectorDeliveryStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ConnectorDeliveryRead]:
    service = ConnectorService(session, settings=settings, registry=registry)
    await service.get_connector(
        organization_id=principal.organization_id, connector_id=connector_id
    )
    deliveries = await ConnectorIngestionService(
        session, settings=settings, registry=registry
    ).deliveries.list_for_connector(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return [ConnectorDeliveryRead.model_validate(item) for item in deliveries]


@router.get(
    "/connectors/{connector_id}/quarantine",
    response_model=list[ConnectorQuarantineRead],
    summary="List quarantined connector records",
)
async def list_connector_quarantine(
    connector_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
    status_filter: ConnectorQuarantineStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ConnectorQuarantineRead]:
    service = ConnectorService(session, settings=settings, registry=registry)
    await service.get_connector(
        organization_id=principal.organization_id, connector_id=connector_id
    )
    records = await ConnectorIngestionService(
        session, settings=settings, registry=registry
    ).quarantines.list_for_connector(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return [ConnectorQuarantineRead.model_validate(item) for item in records]


@router.post(
    "/connectors/{connector_id}/quarantine/{quarantine_id}/retry",
    response_model=ConnectorIngestResult,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Replay a quarantined record",
)
async def retry_quarantine(
    connector_id: str,
    quarantine_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> ConnectorIngestResult:
    return await ConnectorIngestionService(
        session, settings=settings, registry=registry
    ).retry_quarantine(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        quarantine_id=quarantine_id,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )


@router.post(
    "/connectors/{connector_id}/quarantine/{quarantine_id}/discard",
    response_model=ConnectorQuarantineRead,
    summary="Discard a quarantined record",
)
async def discard_quarantine(
    connector_id: str,
    quarantine_id: str,
    payload: ConnectorQuarantineResolve,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> ConnectorQuarantineRead:
    record = await ConnectorIngestionService(
        session, settings=settings, registry=registry
    ).discard_quarantine(
        organization_id=principal.organization_id,
        connector_id=connector_id,
        quarantine_id=quarantine_id,
        note=payload.note,
        actor_user_id=principal.user_id,
        request_id=get_request_id(),
    )
    return ConnectorQuarantineRead.model_validate(record)
