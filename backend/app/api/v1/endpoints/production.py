"""Layer 13 production intelligence routes."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query, Response, status

from app.api.deps import DbSessionDep, PrincipalDep, SettingsDep
from app.production.contracts import (
    AlertSeverity,
    AlertStatus,
    AlertType,
    ReportType,
    TrendGranularity,
)
from app.schemas.production import (
    AlertAssign,
    AlertEvaluateResponse,
    AlertInvestigationCreate,
    AlertInvestigationLink,
    AlertMaintenanceTaskCreate,
    AlertRead,
    AlertResolve,
    AlertRuleCreate,
    AlertRuleRead,
    AlertRuleUpdate,
    DowntimeEventCreate,
    DowntimeEventRead,
    MachineMonitorRead,
    ProductionDashboardRead,
    ProductionHealthRead,
    ProductionReportCreate,
    ProductionReportRead,
    ProductionTargetCreate,
    ProductionTargetRead,
    TrendResponse,
)
from app.schemas.work import TaskRead
from app.services.production import ProductionIntelligenceService

router = APIRouter(prefix="/production", tags=["production"])


def _service(session: DbSessionDep, settings: SettingsDep) -> ProductionIntelligenceService:
    return ProductionIntelligenceService(session, settings=settings)


@router.get("/dashboard", response_model=ProductionDashboardRead, summary="Production dashboard")
async def production_dashboard(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    production_line_id: str | None = Query(default=None, max_length=36),
) -> ProductionDashboardRead:
    data = await _service(session, settings).dashboard(
        organization_id=principal.organization_id,
        start=start,
        end=end,
        production_line_id=production_line_id,
    )
    return ProductionDashboardRead.model_validate(data)


@router.get("/machines", response_model=list[MachineMonitorRead], summary="Machine monitoring")
async def production_machines(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    machine_id: str | None = Query(default=None, max_length=36),
    production_line_id: str | None = Query(default=None, max_length=36),
) -> list[MachineMonitorRead]:
    data = await _service(session, settings).machine_monitor(
        organization_id=principal.organization_id,
        machine_id=machine_id,
        production_line_id=production_line_id,
    )
    return [MachineMonitorRead.model_validate(item) for item in data]


@router.get("/health", response_model=ProductionHealthRead, summary="Production data health")
async def production_health(
    principal: PrincipalDep, session: DbSessionDep, settings: SettingsDep
) -> ProductionHealthRead:
    data = await _service(session, settings).health(organization_id=principal.organization_id)
    return ProductionHealthRead.model_validate(data)


@router.get("/trends", response_model=TrendResponse, summary="Production trends")
async def production_trends(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    granularity: TrendGranularity = Query(default=TrendGranularity.HOUR),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    production_line_id: str | None = Query(default=None, max_length=36),
    machine_id: str | None = Query(default=None, max_length=36),
    metric: str | None = Query(default=None, max_length=80),
) -> TrendResponse:
    data = await _service(session, settings).trend(
        organization_id=principal.organization_id,
        start=start,
        end=end,
        granularity=granularity,
        production_line_id=production_line_id,
        machine_id=machine_id,
        metric=metric,
    )
    return TrendResponse.model_validate(data)


@router.get("/alerts", response_model=list[AlertRead], summary="List industrial alerts")
async def list_alerts(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    status_filter: AlertStatus | None = Query(default=None, alias="status"),
    severity: AlertSeverity | None = Query(default=None),
    alert_type: AlertType | None = Query(default=None),
    machine_id: str | None = Query(default=None, max_length=36),
    production_line_id: str | None = Query(default=None, max_length=36),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[AlertRead]:
    data = await _service(session, settings).list_alerts(
        organization_id=principal.organization_id,
        status=status_filter.value if status_filter else None,
        severity=severity.value if severity else None,
        alert_type=alert_type.value if alert_type else None,
        machine_id=machine_id,
        production_line_id=production_line_id,
        start=start,
        end=end,
        limit=limit,
        offset=offset,
    )
    return [AlertRead.model_validate(item) for item in data]


@router.post(
    "/alerts/evaluate",
    response_model=AlertEvaluateResponse,
    summary="Evaluate threshold, ML, quality, stale and operational alerts",
)
async def evaluate_alerts(
    principal: PrincipalDep, session: DbSessionDep, settings: SettingsDep
) -> AlertEvaluateResponse:
    service = _service(session, settings)
    created = await service.evaluate_alerts(
        organization_id=principal.organization_id, actor_user_id=principal.user_id
    )
    alerts = await service.alert_reads(organization_id=principal.organization_id, alerts=created)
    return AlertEvaluateResponse(
        evaluated=len(await service.rules.list_enabled(organization_id=principal.organization_id)),
        created=len(created),
        alerts=[AlertRead.model_validate(item) for item in alerts],
    )


@router.get(
    "/alerts/rules", response_model=list[AlertRuleRead], summary="List industrial alert rules"
)
async def list_alert_rules(
    principal: PrincipalDep, session: DbSessionDep, settings: SettingsDep
) -> list[AlertRuleRead]:
    rules = await _service(session, settings).list_rules(organization_id=principal.organization_id)
    return [AlertRuleRead.model_validate(item) for item in rules]


@router.post(
    "/alerts/rules",
    response_model=AlertRuleRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an industrial alert rule",
)
async def create_alert_rule(
    payload: AlertRuleCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AlertRuleRead:
    rule = await _service(session, settings).create_rule(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )
    return AlertRuleRead.model_validate(rule)


@router.patch(
    "/alerts/rules/{rule_id}", response_model=AlertRuleRead, summary="Update an alert rule"
)
async def update_alert_rule(
    rule_id: str,
    payload: AlertRuleUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AlertRuleRead:
    rule = await _service(session, settings).update_rule(
        organization_id=principal.organization_id,
        rule_id=rule_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )
    return AlertRuleRead.model_validate(rule)


@router.delete(
    "/alerts/rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an alert rule",
)
async def delete_alert_rule(
    rule_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> Response:
    await _service(session, settings).delete_rule(
        organization_id=principal.organization_id,
        rule_id=rule_id,
        actor_user_id=principal.user_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/alerts/{alert_id}/acknowledge", response_model=AlertRead, summary="Acknowledge an alert"
)
async def acknowledge_alert(
    alert_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AlertRead:
    service = _service(session, settings)
    alert = await service.acknowledge_alert(
        organization_id=principal.organization_id,
        alert_id=alert_id,
        actor_user_id=principal.user_id,
    )
    data = await service.alert_reads(organization_id=principal.organization_id, alerts=[alert])
    return AlertRead.model_validate(data[0])


@router.post("/alerts/{alert_id}/assign", response_model=AlertRead, summary="Assign an alert")
async def assign_alert(
    alert_id: str,
    payload: AlertAssign,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AlertRead:
    service = _service(session, settings)
    alert = await service.assign_alert(
        organization_id=principal.organization_id,
        alert_id=alert_id,
        employee_id=payload.employee_id,
        actor_user_id=principal.user_id,
    )
    data = await service.alert_reads(organization_id=principal.organization_id, alerts=[alert])
    return AlertRead.model_validate(data[0])


@router.post("/alerts/{alert_id}/resolve", response_model=AlertRead, summary="Resolve an alert")
async def resolve_alert(
    alert_id: str,
    payload: AlertResolve,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AlertRead:
    service = _service(session, settings)
    alert = await service.resolve_alert(
        organization_id=principal.organization_id,
        alert_id=alert_id,
        actor_user_id=principal.user_id,
        resolution_note=payload.resolution_note,
    )
    data = await service.alert_reads(organization_id=principal.organization_id, alerts=[alert])
    return AlertRead.model_validate(data[0])


@router.post(
    "/alerts/{alert_id}/maintenance-task",
    response_model=TaskRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a maintenance task from an alert",
)
async def create_maintenance_task(
    alert_id: str,
    payload: AlertMaintenanceTaskCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> TaskRead:
    task = await _service(session, settings).create_maintenance_task(
        organization_id=principal.organization_id,
        alert_id=alert_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )
    return TaskRead.model_validate(task)


@router.post(
    "/alerts/{alert_id}/link-investigation",
    response_model=AlertRead,
    summary="Link an alert to an existing Copilot investigation",
)
async def link_alert_investigation(
    alert_id: str,
    payload: AlertInvestigationLink,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AlertRead:
    service = _service(session, settings)
    alert = await service.link_investigation(
        organization_id=principal.organization_id,
        alert_id=alert_id,
        investigation_id=payload.investigation_id,
        actor_user_id=principal.user_id,
    )
    data = await service.alert_reads(organization_id=principal.organization_id, alerts=[alert])
    return AlertRead.model_validate(data[0])


@router.post(
    "/alerts/{alert_id}/investigate",
    response_model=AlertRead,
    summary="Create a Copilot investigation from an alert",
)
async def investigate_alert(
    alert_id: str,
    payload: AlertInvestigationCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AlertRead:
    service = _service(session, settings)
    alert = await service.create_investigation(
        organization_id=principal.organization_id,
        alert_id=alert_id,
        actor_user_id=principal.user_id,
        permissions=principal.permissions,
        question=payload.question,
    )
    data = await service.alert_reads(organization_id=principal.organization_id, alerts=[alert])
    return AlertRead.model_validate(data[0])


@router.get(
    "/targets", response_model=list[ProductionTargetRead], summary="List production targets"
)
async def list_targets(
    principal: PrincipalDep, session: DbSessionDep, settings: SettingsDep
) -> list[ProductionTargetRead]:
    targets = await _service(session, settings).list_targets(
        organization_id=principal.organization_id
    )
    return [ProductionTargetRead.model_validate(item) for item in targets]


@router.post(
    "/targets",
    response_model=ProductionTargetRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a production target",
)
async def create_target(
    payload: ProductionTargetCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> ProductionTargetRead:
    target = await _service(session, settings).create_target(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )
    return ProductionTargetRead.model_validate(target)


@router.delete(
    "/targets/{target_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a production target",
)
async def delete_target(
    target_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> Response:
    await _service(session, settings).delete_target(
        organization_id=principal.organization_id,
        target_id=target_id,
        actor_user_id=principal.user_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/downtime", response_model=list[DowntimeEventRead], summary="List downtime events")
async def list_downtime(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    production_line_id: str | None = Query(default=None, max_length=36),
    machine_id: str | None = Query(default=None, max_length=36),
) -> list[DowntimeEventRead]:
    events = await _service(session, settings).list_downtime(
        organization_id=principal.organization_id,
        start=start,
        end=end,
        production_line_id=production_line_id,
        machine_id=machine_id,
    )
    return [DowntimeEventRead.model_validate(item) for item in events]


@router.post(
    "/downtime",
    response_model=DowntimeEventRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record a downtime event",
)
async def create_downtime(
    payload: DowntimeEventCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> DowntimeEventRead:
    event = await _service(session, settings).create_downtime(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )
    return DowntimeEventRead.model_validate(event)


@router.get(
    "/reports", response_model=list[ProductionReportRead], summary="List production reports"
)
async def list_reports(
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
    report_type: ReportType | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ProductionReportRead]:
    reports = await _service(session, settings).list_reports(
        organization_id=principal.organization_id,
        report_type=report_type.value if report_type else None,
        limit=limit,
    )
    return [ProductionReportRead.model_validate(item) for item in reports]


@router.post(
    "/reports",
    response_model=ProductionReportRead,
    status_code=status.HTTP_201_CREATED,
    summary="Generate an evidence-based production report",
)
async def generate_report(
    payload: ProductionReportCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> ProductionReportRead:
    report = await _service(session, settings).generate_report(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )
    return ProductionReportRead.model_validate(report)


@router.get(
    "/reports/{report_id}", response_model=ProductionReportRead, summary="Get a production report"
)
async def get_report(
    report_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> ProductionReportRead:
    report = await _service(session, settings).get_report(
        organization_id=principal.organization_id, report_id=report_id
    )
    return ProductionReportRead.model_validate(report)
