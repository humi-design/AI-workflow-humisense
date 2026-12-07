"""Public signed webhook receiver.

The URL carries an unguessable connector key; the HMAC signature is the
credential. No bearer token or tenant header is accepted here.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Request, Response, status

from app.api.deps import ConnectorRegistryDep, DbSessionDep, SettingsDep
from app.core.errors import (
    NotFoundError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)
from app.core.logging import get_request_id
from app.models.enums import ConnectorRunType, ConnectorStatus
from app.schemas.connectors import WebhookAccepted
from app.services.connectors import ConnectorService
from app.services.ingestion import ConnectorIngestionService

router = APIRouter(tags=["webhooks"])


@router.get(
    "/webhooks/{webhook_key}",
    summary="Complete a connector webhook verification challenge",
    include_in_schema=False,
)
async def verify_webhook(
    webhook_key: str,
    request: Request,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> Response:
    service = ConnectorService(session, settings=settings, registry=registry)
    connector = await service.get_by_webhook_key(webhook_key)
    if connector.status is not ConnectorStatus.ACTIVE:
        raise NotFoundError("The webhook endpoint was not found.")
    definition = service.definition_for(connector)
    if not definition.operational or not definition.supports_webhook:
        raise NotFoundError("The webhook endpoint was not found.")
    context = service.build_context(connector)
    verification = definition.webhook_verification(
        context,
        query=dict(request.query_params),
        payload=None,
        headers=request.headers,
    )
    if verification is None:
        raise NotFoundError("The webhook endpoint was not found.")
    status_code, content, media_type = verification
    return Response(content=content, media_type=media_type, status_code=status_code)


@router.post(
    "/webhooks/{webhook_key}",
    response_model=WebhookAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Receive a signed connector webhook",
)
async def receive_webhook(
    webhook_key: str,
    request: Request,
    session: DbSessionDep,
    settings: SettingsDep,
    registry: ConnectorRegistryDep,
) -> WebhookAccepted:
    service = ConnectorService(session, settings=settings, registry=registry)
    connector = await service.get_by_webhook_key(webhook_key)
    if connector.status is not ConnectorStatus.ACTIVE:
        raise NotFoundError("The webhook endpoint was not found.")
    definition = service.definition_for(connector)
    if not definition.operational or not definition.supports_webhook:
        raise NotFoundError("The webhook endpoint was not found.")

    content_type = request.headers.get("content-type", "")
    if not (
        content_type.startswith("application/json")
        or content_type.startswith("application/")
        and "+json" in content_type
    ):
        raise UnsupportedMediaTypeError("Webhook payloads must be JSON.")

    config = definition.config_model.model_validate(connector.config)
    body = await request.body()
    if len(body) > config.max_bytes:
        raise PayloadTooLargeError(
            f"The webhook payload exceeds the {config.max_bytes} byte connector limit."
        )
    try:
        parsed = json.loads(body) if body else None
    except json.JSONDecodeError:
        parsed = None
    context = service.build_context(connector)
    verification = definition.webhook_verification(
        context,
        query=dict(request.query_params),
        payload=parsed if isinstance(parsed, dict) else None,
        headers=request.headers,
        raw_body=body,
    )
    if verification is not None:
        status_code, content, media_type = verification
        return Response(content=content, media_type=media_type, status_code=status_code)
    records = await definition.receive(context, body, request.headers)
    result = await ConnectorIngestionService(
        session, settings=settings, registry=registry
    ).ingest_records(
        connector=connector,
        definition=definition,
        records=records,
        run_type=ConnectorRunType.WEBHOOK,
        actor_user_id=None,
        request_id=get_request_id(),
    )
    return WebhookAccepted(
        run_id=result.run_id,
        records_received=result.records_received,
        records_ingested=result.records_ingested,
        records_duplicate=result.records_duplicate,
        records_quarantined=result.records_quarantined,
        records_failed=result.records_failed,
    )
