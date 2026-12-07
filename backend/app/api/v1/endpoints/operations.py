"""Audit and notification routes."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import DbSessionDep, PrincipalDep, require_permission
from app.core.logging import get_request_id
from app.models.enums import NotificationStatus
from app.schemas.operations import AuditEventRead, NotificationRead, NotificationUpdate
from app.services.operations import AuditService, NotificationService
from app.services.permissions import AUDIT_READ

router = APIRouter(tags=["operations"])


@router.get(
    "/audit-events/export",
    summary="Export audit events with a SHA-256 manifest",
)
async def export_audit_events(
    principal: PrincipalDep,
    session: DbSessionDep,
    export_format: str = Query(default="json", alias="format", pattern="^(csv|json)$"),
    entity_type: str | None = None,
    entity_id: str | None = None,
    action: str | None = None,
    actor_user_id: str | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
) -> Response:
    body, media_type, count, manifest = await AuditService(session).export(
        organization_id=principal.organization_id,
        export_format=export_format,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor_user_id=actor_user_id,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
        actor_export_user_id=principal.user_id,
        request_id=get_request_id(),
    )
    return Response(
        content=body,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="audit-events.{export_format}"',
            "X-Audit-Event-Count": str(count),
            "X-Audit-Manifest-SHA256": manifest,
        },
    )


@router.get("/audit-events/verify", summary="Verify the audit hash chain")
async def verify_audit_chain(
    principal: PrincipalDep,
    session: DbSessionDep,
    _: object = Depends(require_permission(AUDIT_READ)),
) -> dict[str, object]:
    return await AuditService(session).verify_chain(organization_id=principal.organization_id)


@router.get("/audit-events", response_model=list[AuditEventRead], summary="List audit events")
async def list_audit_events(
    principal: PrincipalDep,
    session: DbSessionDep,
    entity_type: str | None = None,
    entity_id: str | None = None,
    action: str | None = None,
    actor_user_id: str | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[AuditEventRead]:
    events = await AuditService(session).list(
        organization_id=principal.organization_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor_user_id=actor_user_id,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
        limit=limit,
        offset=offset,
    )
    return [AuditEventRead.model_validate(item) for item in events]


@router.get(
    "/notifications",
    response_model=list[NotificationRead],
    summary="List the caller's notifications",
)
async def list_notifications(
    principal: PrincipalDep,
    session: DbSessionDep,
    status_filter: NotificationStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[NotificationRead]:
    notifications = await NotificationService(session).list_for_user(
        organization_id=principal.organization_id,
        recipient_user_id=principal.user_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return [NotificationRead.model_validate(item) for item in notifications]


@router.patch(
    "/notifications/{notification_id}",
    response_model=NotificationRead,
    summary="Update the caller's notification status",
)
async def update_notification(
    notification_id: str,
    payload: NotificationUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> NotificationRead:
    notification = await NotificationService(session).update_status(
        organization_id=principal.organization_id,
        recipient_user_id=principal.user_id,
        notification_id=notification_id,
        payload=payload,
    )
    return NotificationRead.model_validate(notification)
