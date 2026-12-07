"""Retention and alert operations routes."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import DbSessionDep, SettingsDep, require_permission
from app.schemas.ai_platform import AlertRuleCreate, RetentionExecuteRequest, RetentionPolicyCreate
from app.security import Principal
from app.services.alerts import AlertService
from app.services.permissions import OPERATIONS_MANAGE
from app.services.retention import DATA_CLASSES, RetentionService

router = APIRouter(tags=["operations-platform"])
OperationsManager = Annotated[Principal, Depends(require_permission(OPERATIONS_MANAGE))]


def _policy_read(policy: Any) -> dict[str, Any]:
    return {
        "id": policy.id,
        "data_class": policy.data_class,
        "retention_days": policy.retention_days,
        "enabled": policy.enabled,
        "legal_hold": policy.legal_hold,
        "archive_before_delete": policy.archive_before_delete,
        "updated_at": policy.updated_at,
    }


def _run_read(run: Any) -> dict[str, Any]:
    return {
        "id": run.id,
        "data_class": run.data_class,
        "mode": run.mode,
        "status": run.status,
        "cutoff": run.cutoff,
        "deleted_count": run.deleted_count,
        "archived_count": run.archived_count,
        "details_json": run.details_json,
        "error_message": run.error_message,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
    }


@router.get("/operations/retention/data-classes", summary="List retention data classes")
async def retention_classes(principal: OperationsManager) -> dict[str, str]:
    return DATA_CLASSES


@router.get("/operations/retention/policies", summary="List retention policies")
async def list_retention_policies(
    principal: OperationsManager, session: DbSessionDep, settings: SettingsDep
) -> list[dict[str, Any]]:
    policies = await RetentionService(session, settings=settings).list_policies(
        organization_id=principal.organization_id
    )
    return [_policy_read(policy) for policy in policies]


@router.put("/operations/retention/policies", summary="Create or update a retention policy")
async def upsert_retention_policy(
    payload: RetentionPolicyCreate,
    principal: OperationsManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    policy = await RetentionService(session, settings=settings).upsert_policy(
        organization_id=principal.organization_id,
        data_class=payload.data_class,
        retention_days=payload.retention_days,
        enabled=payload.enabled,
        legal_hold=payload.legal_hold,
        archive_before_delete=payload.archive_before_delete,
        actor_user_id=principal.user_id,
    )
    return _policy_read(policy)


@router.post("/operations/retention/execute", summary="Run a retention policy")
async def execute_retention(
    data_class: str,
    payload: RetentionExecuteRequest,
    principal: OperationsManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    run = await RetentionService(session, settings=settings).execute(
        organization_id=principal.organization_id,
        data_class=data_class,
        dry_run=payload.dry_run,
        limit=payload.limit,
        actor_user_id=principal.user_id,
    )
    return _run_read(run)


@router.get("/operations/retention/runs", summary="List retention runs")
async def list_retention_runs(
    principal: OperationsManager,
    session: DbSessionDep,
    settings: SettingsDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    runs = await RetentionService(session, settings=settings).runs.list(
        organization_id=principal.organization_id, limit=limit
    )
    return [_run_read(run) for run in runs]


@router.get("/operations/alerts/rules", summary="List alert rules")
async def list_alert_rules(
    principal: OperationsManager, session: DbSessionDep, settings: SettingsDep
) -> list[dict[str, Any]]:
    rules = await AlertService(session, settings=settings).list_rules(
        organization_id=principal.organization_id
    )
    return [
        {
            "id": rule.id,
            "key": rule.key,
            "name": rule.name,
            "condition_type": rule.condition_type,
            "threshold": rule.threshold,
            "window_minutes": rule.window_minutes,
            "severity": rule.severity,
            "channel": rule.channel,
            "recipients": rule.recipients,
            "enabled": rule.enabled,
            "last_triggered_at": rule.last_triggered_at,
        }
        for rule in rules
    ]


@router.post(
    "/operations/alerts/rules",
    status_code=status.HTTP_201_CREATED,
    summary="Create an alert rule",
)
async def create_alert_rule(
    payload: AlertRuleCreate,
    principal: OperationsManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    rule = await AlertService(session, settings=settings).create_rule(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )
    return {"id": rule.id, "key": rule.key, "enabled": rule.enabled}


@router.post("/operations/alerts/evaluate", summary="Evaluate alert rules now")
async def evaluate_alerts(
    principal: OperationsManager, session: DbSessionDep, settings: SettingsDep
) -> dict[str, int]:
    fired = await AlertService(session, settings=settings).evaluate(
        organization_id=principal.organization_id
    )
    return {"fired": len(fired)}


@router.get("/operations/alerts/events", summary="List alert events")
async def list_alert_events(
    principal: OperationsManager,
    session: DbSessionDep,
    settings: SettingsDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    events = await AlertService(session, settings=settings).list_events(
        organization_id=principal.organization_id, limit=limit
    )
    return [
        {
            "id": event.id,
            "rule_id": event.rule_id,
            "severity": event.severity,
            "title": event.title,
            "body": event.body,
            "status": event.status,
            "triggered_at": event.triggered_at,
            "acknowledged_at": event.acknowledged_at,
        }
        for event in events
    ]


@router.post("/operations/alerts/events/{event_id}/acknowledge", summary="Acknowledge an alert")
async def acknowledge_alert(
    event_id: str,
    principal: OperationsManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    event = await AlertService(session, settings=settings).acknowledge(
        organization_id=principal.organization_id,
        event_id=event_id,
        actor_user_id=principal.user_id,
    )
    return {"id": event.id, "status": event.status, "acknowledged_at": event.acknowledged_at}
