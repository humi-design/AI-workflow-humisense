"""Humisense Mini floating assistant routes."""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.api.deps import DbSessionDep, PrincipalDep
from app.schemas.mini import MiniNotificationsRead, MiniSummaryRead
from app.services.mini import MiniService

router = APIRouter(prefix="/mini", tags=["mini"])


@router.get("/summary", response_model=MiniSummaryRead, summary="Mini work and source summary")
async def mini_summary(
    principal: PrincipalDep,
    session: DbSessionDep,
) -> MiniSummaryRead:
    return await MiniService(session).summary(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=set(principal.permissions),
    )


@router.get(
    "/notifications",
    response_model=MiniNotificationsRead,
    summary="Mini actionable notifications",
)
async def mini_notifications(
    principal: PrincipalDep,
    session: DbSessionDep,
    limit: int = Query(default=20, ge=1, le=50),
) -> MiniNotificationsRead:
    return await MiniService(session).notification_feed(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=set(principal.permissions),
        limit=limit,
    )
