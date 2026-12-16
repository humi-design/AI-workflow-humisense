"""Layer 09 AI workforce routes."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import DbSessionDep, SettingsDep, require_permission
from app.core.errors import BadRequestError
from app.models.enums import ApprovalStatus
from app.schemas.work import (
    ApprovalDecision,
    ApprovalEdit,
    ApprovalRead,
    ApprovalReassign,
    ApprovalRevision,
)
from app.schemas.workforce import (
    WorkforceAgentCreate,
    WorkforceAgentUpdate,
    WorkforceOverview,
    WorkforceResumeRequest,
    WorkforceRunDetail,
    WorkforceRunRead,
    WorkforceRunStart,
)
from app.security import Principal
from app.services.permissions import AI_MANAGE, AI_READ, APPROVAL_DECIDE
from app.services.work import ApprovalService
from app.services.workforce import WorkforceService

router = APIRouter(tags=["workforce"])
AIReader = Annotated[Principal, Depends(require_permission(AI_READ))]
AIManager = Annotated[Principal, Depends(require_permission(AI_MANAGE))]
ApprovalDecider = Annotated[Principal, Depends(require_permission(APPROVAL_DECIDE))]


@router.get("/workforce/overview", response_model=WorkforceOverview)
async def workforce_overview(
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await WorkforceService(session, settings=settings).overview(
        organization_id=principal.organization_id
    )


@router.get("/workforce/agents")
async def list_workforce_agents(
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> list[dict[str, Any]]:
    return await WorkforceService(session, settings=settings).list_agents(
        organization_id=principal.organization_id
    )


@router.post("/workforce/agents", status_code=status.HTTP_201_CREATED)
async def create_workforce_agent(
    payload: WorkforceAgentCreate,
    principal: AIManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await WorkforceService(session, settings=settings).create_agent(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )


@router.post("/workforce/agents/defaults", status_code=status.HTTP_201_CREATED)
async def install_default_workforce_agents(
    principal: AIManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> list[dict[str, Any]]:
    service = WorkforceService(session, settings=settings)
    created = await service.ensure_default_agents(
        organization_id=principal.organization_id, actor_user_id=principal.user_id
    )
    return [service.to_agent_read(agent) for agent in created]


@router.get("/workforce/agents/{agent_id}")
async def get_workforce_agent(
    agent_id: str,
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    service = WorkforceService(session, settings=settings)
    agent = await service.get_agent(organization_id=principal.organization_id, agent_id=agent_id)
    return service.to_agent_read(agent)


@router.patch("/workforce/agents/{agent_id}")
async def update_workforce_agent(
    agent_id: str,
    payload: WorkforceAgentUpdate,
    principal: AIManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await WorkforceService(session, settings=settings).update_agent(
        organization_id=principal.organization_id,
        agent_id=agent_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )


@router.get("/workforce/tools")
async def workforce_tools(
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return WorkforceService(session, settings=settings).tool_catalog()


@router.post(
    "/workforce/runs", response_model=WorkforceRunRead, status_code=status.HTTP_201_CREATED
)
async def start_workforce_run(
    payload: WorkforceRunStart,
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    service = WorkforceService(session, settings=settings)
    run = await service.start_run(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
        permissions=set(principal.permissions),
    )
    return service.to_run_read(run)


@router.get("/workforce/runs", response_model=list[WorkforceRunRead])
async def list_workforce_runs(
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
    status_filter: str | None = Query(default=None, alias="status"),
    agent_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    return await WorkforceService(session, settings=settings).list_runs(
        organization_id=principal.organization_id,
        status=status_filter,
        agent_id=agent_id,
        limit=limit,
        offset=offset,
    )


@router.get("/workforce/runs/{run_id}", response_model=WorkforceRunDetail)
async def get_workforce_run(
    run_id: str,
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await WorkforceService(session, settings=settings).get_run_detail(
        organization_id=principal.organization_id, run_id=run_id
    )


@router.post("/workforce/runs/{run_id}/cancel", response_model=WorkforceRunRead)
async def cancel_workforce_run(
    run_id: str,
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    service = WorkforceService(session, settings=settings)
    run = await service.cancel_run(
        organization_id=principal.organization_id,
        run_id=run_id,
        actor_user_id=principal.user_id,
    )
    return service.to_run_read(run)


@router.post("/workforce/runs/{run_id}/resume", response_model=WorkforceRunRead)
async def resume_workforce_run(
    run_id: str,
    payload: WorkforceResumeRequest,
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    service = WorkforceService(session, settings=settings)
    run = await service.get_run(organization_id=principal.organization_id, run_id=run_id)
    if run.status != "awaiting_employee":
        raise BadRequestError("Only an employee-blocked run can be resumed here.")
    run = await service.resume_employee(
        organization_id=principal.organization_id,
        run_id=run_id,
        actor_user_id=principal.user_id,
        note=payload.note,
    )
    return service.to_run_read(run)


@router.post("/workforce/runs/{run_id}/retry", response_model=WorkforceRunRead)
async def retry_workforce_run(
    run_id: str,
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    service = WorkforceService(session, settings=settings)
    run = await service.retry_run(
        organization_id=principal.organization_id,
        run_id=run_id,
        actor_user_id=principal.user_id,
    )
    return service.to_run_read(run)


@router.get("/workforce/approvals", response_model=list[ApprovalRead])
async def list_workforce_approvals(
    principal: AIReader,
    session: DbSessionDep,
    status_filter: ApprovalStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[Any]:
    return await ApprovalService(session).list(
        organization_id=principal.organization_id,
        status=status_filter,
        target_type="agent_action",
        limit=limit,
        offset=offset,
    )


@router.get("/workforce/approvals/{approval_id}", response_model=ApprovalRead)
async def get_workforce_approval(
    approval_id: str,
    principal: AIReader,
    session: DbSessionDep,
) -> Any:
    approval = await ApprovalService(session).get_or_404(
        organization_id=principal.organization_id, approval_id=approval_id
    )
    if approval.target_type != "agent_action":
        raise BadRequestError("The approval is not a workforce action.")
    return approval


@router.post("/workforce/approvals/{approval_id}/edit", response_model=ApprovalRead)
async def edit_workforce_approval(
    approval_id: str,
    payload: ApprovalEdit,
    principal: ApprovalDecider,
    session: DbSessionDep,
) -> Any:
    return await ApprovalService(session).edit(
        organization_id=principal.organization_id,
        approval_id=approval_id,
        payload=payload,
        edited_by_user_id=principal.user_id,
    )


@router.post("/workforce/approvals/{approval_id}/revision", response_model=ApprovalRead)
async def request_workforce_approval_revision(
    approval_id: str,
    payload: ApprovalRevision,
    principal: ApprovalDecider,
    session: DbSessionDep,
) -> Any:
    return await ApprovalService(session).request_revision(
        organization_id=principal.organization_id,
        approval_id=approval_id,
        payload=payload,
        requested_by_user_id=principal.user_id,
    )


@router.post("/workforce/approvals/{approval_id}/reassign", response_model=ApprovalRead)
async def reassign_workforce_approval(
    approval_id: str,
    payload: ApprovalReassign,
    principal: ApprovalDecider,
    session: DbSessionDep,
) -> Any:
    return await ApprovalService(session).reassign(
        organization_id=principal.organization_id,
        approval_id=approval_id,
        payload=payload,
        reassigned_by_user_id=principal.user_id,
    )


@router.post("/workforce/approvals/{approval_id}/decision", response_model=ApprovalRead)
async def decide_workforce_approval(
    approval_id: str,
    payload: ApprovalDecision,
    principal: ApprovalDecider,
    session: DbSessionDep,
) -> Any:
    return await ApprovalService(session).decide(
        organization_id=principal.organization_id,
        approval_id=approval_id,
        payload=payload,
        decided_by_user_id=principal.user_id,
    )
