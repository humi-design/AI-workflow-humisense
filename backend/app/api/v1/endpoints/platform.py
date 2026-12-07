"""Explicit platform-administrator organization lifecycle routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.deps import (
    DbSessionDep,
    PlatformAdminDep,
    SettingsDep,
    require_step_up,
)
from app.schemas.platform import (
    LifecycleEventRead,
    LifecycleTransitionRequest,
    PlatformOrganizationRead,
)
from app.services.platform import PlatformService

router = APIRouter(prefix="/platform", tags=["platform"])


@router.get(
    "/organizations",
    response_model=list[PlatformOrganizationRead],
    summary="List organizations (platform administration only)",
)
async def list_organizations(
    principal: PlatformAdminDep,
    session: DbSessionDep,
    settings: SettingsDep,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[PlatformOrganizationRead]:
    del principal
    organizations = await PlatformService(session, settings=settings).list_organizations(
        limit=limit, offset=offset
    )
    return [PlatformOrganizationRead.model_validate(item) for item in organizations]


@router.get(
    "/organizations/{organization_id}/history",
    response_model=list[LifecycleEventRead],
    summary="Read organization lifecycle history",
)
async def organization_history(
    organization_id: str,
    principal: PlatformAdminDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> list[LifecycleEventRead]:
    del principal
    events = await PlatformService(session, settings=settings).history(
        organization_id=organization_id
    )
    return [LifecycleEventRead.model_validate(item) for item in events]


async def _transition(
    *,
    organization_id: str,
    action: str,
    payload: LifecycleTransitionRequest | None,
    principal,
    session,
    settings,
):
    return await PlatformService(session, settings=settings).transition(
        organization_id=organization_id,
        action=action,
        actor_user_id=principal.user_id,
        reason=payload.reason if payload else None,
    )


@router.post(
    "/organizations/{organization_id}/suspend",
    response_model=PlatformOrganizationRead,
    dependencies=[Depends(require_step_up)],
    summary="Suspend an organization",
)
async def suspend_organization(
    organization_id: str,
    principal: PlatformAdminDep,
    session: DbSessionDep,
    settings: SettingsDep,
    payload: LifecycleTransitionRequest | None = None,
) -> PlatformOrganizationRead:
    organization = await _transition(
        organization_id=organization_id,
        action="suspend",
        payload=payload,
        principal=principal,
        session=session,
        settings=settings,
    )
    return PlatformOrganizationRead.model_validate(organization)


@router.post(
    "/organizations/{organization_id}/archive",
    response_model=PlatformOrganizationRead,
    dependencies=[Depends(require_step_up)],
    summary="Archive an organization",
)
async def archive_organization(
    organization_id: str,
    principal: PlatformAdminDep,
    session: DbSessionDep,
    settings: SettingsDep,
    payload: LifecycleTransitionRequest | None = None,
) -> PlatformOrganizationRead:
    organization = await _transition(
        organization_id=organization_id,
        action="archive",
        payload=payload,
        principal=principal,
        session=session,
        settings=settings,
    )
    return PlatformOrganizationRead.model_validate(organization)


@router.post(
    "/organizations/{organization_id}/activate",
    response_model=PlatformOrganizationRead,
    dependencies=[Depends(require_step_up)],
    summary="Activate a suspended organization",
)
async def activate_organization(
    organization_id: str,
    principal: PlatformAdminDep,
    session: DbSessionDep,
    settings: SettingsDep,
    payload: LifecycleTransitionRequest | None = None,
) -> PlatformOrganizationRead:
    organization = await _transition(
        organization_id=organization_id,
        action="activate",
        payload=payload,
        principal=principal,
        session=session,
        settings=settings,
    )
    return PlatformOrganizationRead.model_validate(organization)


@router.post(
    "/organizations/{organization_id}/reactivate",
    response_model=PlatformOrganizationRead,
    dependencies=[Depends(require_step_up)],
    summary="Reactivate an archived organization",
)
async def reactivate_organization(
    organization_id: str,
    principal: PlatformAdminDep,
    session: DbSessionDep,
    settings: SettingsDep,
    payload: LifecycleTransitionRequest | None = None,
) -> PlatformOrganizationRead:
    organization = await _transition(
        organization_id=organization_id,
        action="reactivate",
        payload=payload,
        principal=principal,
        session=session,
        settings=settings,
    )
    return PlatformOrganizationRead.model_validate(organization)
