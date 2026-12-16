"""Unified Inbox routes."""

from __future__ import annotations

from fastapi import APIRouter, Query, status

from app.api.deps import DbSessionDep, PrincipalDep
from app.models.enums import WorkItemPriority
from app.schemas.inbox import (
    InboxAssignmentUpdate,
    InboxCategory,
    InboxCommentCreate,
    InboxCommentRead,
    InboxItemDetailRead,
    InboxItemRead,
    InboxItemType,
    InboxPageRead,
    InboxPollRead,
    InboxPriorityUpdate,
    InboxReopen,
    InboxResolve,
    InboxSort,
    InboxSortDirection,
    InboxSourceGroup,
    InboxStatusUpdate,
    InboxWorkItemCreate,
)
from app.services.inbox import InboxService

router = APIRouter(prefix="/inbox", tags=["inbox"])


@router.get("/items", response_model=InboxPageRead, summary="List unified inbox items")
async def list_inbox_items(
    principal: PrincipalDep,
    session: DbSessionDep,
    category: InboxCategory = Query(default=InboxCategory.ALL),
    q: str | None = Query(default=None, max_length=200),
    source: str | None = Query(default=None, max_length=80),
    source_group: InboxSourceGroup = Query(default=InboxSourceGroup.ALL),
    priority: WorkItemPriority | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status", max_length=40),
    assigned_employee_id: str | None = Query(default=None, max_length=36),
    sort: InboxSort = Query(default=InboxSort.RECEIVED),
    direction: InboxSortDirection = Query(default=InboxSortDirection.DESC),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> InboxPageRead:
    return await InboxService(session).list_items(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=set(principal.permissions),
        category=category,
        query=q,
        source=source,
        source_group=source_group,
        priority=priority,
        status=status_filter,
        assigned_employee_id=assigned_employee_id,
        sort=sort,
        direction=direction,
        limit=limit,
        offset=offset,
    )


@router.get("/poll", response_model=InboxPollRead, summary="Poll inbox counts and revision")
async def poll_inbox(
    principal: PrincipalDep,
    session: DbSessionDep,
) -> InboxPollRead:
    return await InboxService(session).poll(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=set(principal.permissions),
    )


@router.post(
    "/items",
    response_model=InboxItemRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a manual inbox item",
)
async def create_inbox_item(
    payload: InboxWorkItemCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> InboxItemRead:
    return await InboxService(session).create_work_item(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=set(principal.permissions),
        payload=payload,
    )


@router.get(
    "/items/{item_type}/{item_id}",
    response_model=InboxItemDetailRead,
    summary="Get an inbox item with comments, AI runs and approvals",
)
async def get_inbox_item(
    item_type: InboxItemType,
    item_id: str,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> InboxItemDetailRead:
    return await InboxService(session).get_detail(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=set(principal.permissions),
        item_type=item_type,
        item_id=item_id,
    )


@router.patch(
    "/items/{item_type}/{item_id}/assignment",
    response_model=InboxItemRead,
    summary="Assign or reassign an inbox item",
)
async def assign_inbox_item(
    item_type: InboxItemType,
    item_id: str,
    payload: InboxAssignmentUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> InboxItemRead:
    return await InboxService(session).assign_item(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=set(principal.permissions),
        item_type=item_type,
        item_id=item_id,
        assigned_employee_id=payload.assigned_employee_id,
    )


@router.patch(
    "/items/{item_type}/{item_id}/priority",
    response_model=InboxItemRead,
    summary="Change inbox item priority",
)
async def change_inbox_priority(
    item_type: InboxItemType,
    item_id: str,
    payload: InboxPriorityUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> InboxItemRead:
    return await InboxService(session).set_priority(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=set(principal.permissions),
        item_type=item_type,
        item_id=item_id,
        payload=payload,
    )


@router.patch(
    "/items/{item_type}/{item_id}/status",
    response_model=InboxItemRead,
    summary="Transition inbox item status",
)
async def change_inbox_status(
    item_type: InboxItemType,
    item_id: str,
    payload: InboxStatusUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> InboxItemRead:
    return await InboxService(session).change_status(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=set(principal.permissions),
        item_type=item_type,
        item_id=item_id,
        payload=payload,
    )


@router.post(
    "/items/{item_type}/{item_id}/resolve",
    response_model=InboxItemRead,
    summary="Mark an inbox item resolved",
)
async def resolve_inbox_item(
    item_type: InboxItemType,
    item_id: str,
    payload: InboxResolve,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> InboxItemRead:
    return await InboxService(session).resolve_item(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=set(principal.permissions),
        item_type=item_type,
        item_id=item_id,
        note=payload.note,
    )


@router.post(
    "/items/{item_type}/{item_id}/reopen",
    response_model=InboxItemRead,
    summary="Reopen an inbox item",
)
async def reopen_inbox_item(
    item_type: InboxItemType,
    item_id: str,
    payload: InboxReopen,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> InboxItemRead:
    return await InboxService(session).reopen_item(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=set(principal.permissions),
        item_type=item_type,
        item_id=item_id,
        note=payload.note,
    )


@router.post(
    "/items/{item_type}/{item_id}/comments",
    response_model=InboxCommentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add an inbox item comment",
)
async def add_inbox_comment(
    item_type: InboxItemType,
    item_id: str,
    payload: InboxCommentCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> InboxCommentRead:
    return await InboxService(session).add_comment(
        organization_id=principal.organization_id,
        user_id=principal.user_id,
        permissions=set(principal.permissions),
        item_type=item_type,
        item_id=item_id,
        payload=payload,
    )
