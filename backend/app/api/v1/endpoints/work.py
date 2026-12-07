"""Work intake, task lifecycle, AI execution and approval routes."""

from __future__ import annotations

from fastapi import APIRouter, Query, Response, status

from app.api.deps import DbSessionDep, PrincipalDep
from app.models.enums import (
    ApprovalStatus,
    TaskStatus,
    WorkItemPriority,
    WorkItemStatus,
)
from app.schemas.work import (
    AIExecutionComplete,
    AIExecutionCreate,
    AIExecutionRead,
    ApprovalCreate,
    ApprovalDecision,
    ApprovalRead,
    ApprovalResult,
    TaskCommentCreate,
    TaskCommentRead,
    TaskCreate,
    TaskRead,
    TaskStatusUpdate,
    TaskUpdate,
    WorkItemCreate,
    WorkItemRead,
    WorkItemUpdate,
)
from app.services.work import (
    AIExecutionService,
    ApprovalService,
    TaskService,
    WorkItemService,
)

router = APIRouter(tags=["work"])


@router.post(
    "/work-items",
    response_model=WorkItemRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a work item",
)
async def create_work_item(
    payload: WorkItemCreate, principal: PrincipalDep, session: DbSessionDep
) -> WorkItemRead:
    item = await WorkItemService(session).create(
        organization_id=principal.organization_id, payload=payload
    )
    return WorkItemRead.model_validate(item)


@router.get("/work-items", response_model=list[WorkItemRead], summary="List work items")
async def list_work_items(
    principal: PrincipalDep,
    session: DbSessionDep,
    status_filter: WorkItemStatus | None = Query(default=None, alias="status"),
    assigned_employee_id: str | None = None,
    priority: WorkItemPriority | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[WorkItemRead]:
    items = await WorkItemService(session).list(
        organization_id=principal.organization_id,
        status=status_filter,
        assigned_employee_id=assigned_employee_id,
        priority=priority,
        limit=limit,
        offset=offset,
    )
    return [WorkItemRead.model_validate(item) for item in items]


@router.get("/work-items/{work_item_id}", response_model=WorkItemRead, summary="Get a work item")
async def get_work_item(
    work_item_id: str, principal: PrincipalDep, session: DbSessionDep
) -> WorkItemRead:
    item = await WorkItemService(session).get_or_404(
        organization_id=principal.organization_id, work_item_id=work_item_id
    )
    return WorkItemRead.model_validate(item)


@router.patch(
    "/work-items/{work_item_id}", response_model=WorkItemRead, summary="Update a work item"
)
async def update_work_item(
    work_item_id: str,
    payload: WorkItemUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> WorkItemRead:
    item = await WorkItemService(session).update(
        organization_id=principal.organization_id,
        work_item_id=work_item_id,
        payload=payload,
    )
    return WorkItemRead.model_validate(item)


@router.delete(
    "/work-items/{work_item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft delete a work item",
)
async def delete_work_item(
    work_item_id: str, principal: PrincipalDep, session: DbSessionDep
) -> Response:
    await WorkItemService(session).delete(
        organization_id=principal.organization_id, work_item_id=work_item_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/tasks",
    response_model=TaskRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a business task",
)
async def create_task(
    payload: TaskCreate, principal: PrincipalDep, session: DbSessionDep
) -> TaskRead:
    task = await TaskService(session).create(
        organization_id=principal.organization_id,
        payload=payload,
        created_by_user_id=principal.user_id,
    )
    return TaskRead.model_validate(task)


@router.get("/tasks", response_model=list[TaskRead], summary="List tasks")
async def list_tasks(
    principal: PrincipalDep,
    session: DbSessionDep,
    status_filter: TaskStatus | None = Query(default=None, alias="status"),
    assigned_employee_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[TaskRead]:
    tasks = await TaskService(session).list(
        organization_id=principal.organization_id,
        status=status_filter,
        assigned_employee_id=assigned_employee_id,
        limit=limit,
        offset=offset,
    )
    return [TaskRead.model_validate(task) for task in tasks]


@router.get("/tasks/{task_id}", response_model=TaskRead, summary="Get a task")
async def get_task(task_id: str, principal: PrincipalDep, session: DbSessionDep) -> TaskRead:
    task = await TaskService(session).get_or_404(
        organization_id=principal.organization_id, task_id=task_id
    )
    return TaskRead.model_validate(task)


@router.patch("/tasks/{task_id}", response_model=TaskRead, summary="Update a task")
async def update_task(
    task_id: str, payload: TaskUpdate, principal: PrincipalDep, session: DbSessionDep
) -> TaskRead:
    task = await TaskService(session).update(
        organization_id=principal.organization_id, task_id=task_id, payload=payload
    )
    return TaskRead.model_validate(task)


@router.patch(
    "/tasks/{task_id}/status",
    response_model=TaskRead,
    summary="Transition the AI task lifecycle",
)
async def transition_task(
    task_id: str,
    payload: TaskStatusUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> TaskRead:
    task = await TaskService(session).transition(
        organization_id=principal.organization_id, task_id=task_id, status=payload.status
    )
    return TaskRead.model_validate(task)


@router.get(
    "/tasks/{task_id}/comments",
    response_model=list[TaskCommentRead],
    summary="List task comments",
)
async def list_task_comments(
    task_id: str, principal: PrincipalDep, session: DbSessionDep
) -> list[TaskCommentRead]:
    comments = await TaskService(session).list_comments(
        organization_id=principal.organization_id, task_id=task_id
    )
    return [TaskCommentRead.model_validate(item) for item in comments]


@router.post(
    "/tasks/{task_id}/comments",
    response_model=TaskCommentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a task comment",
)
async def create_task_comment(
    task_id: str,
    payload: TaskCommentCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> TaskCommentRead:
    comment = await TaskService(session).add_comment(
        organization_id=principal.organization_id,
        task_id=task_id,
        payload=payload,
        author_user_id=principal.user_id,
    )
    return TaskCommentRead.model_validate(comment)


@router.delete(
    "/tasks/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft delete a task",
)
async def delete_task(
    task_id: str, principal: PrincipalDep, session: DbSessionDep
) -> Response:
    await TaskService(session).delete(
        organization_id=principal.organization_id, task_id=task_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/tasks/{task_id}/ai-executions",
    response_model=AIExecutionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Start an AI execution for a task",
)
async def start_ai_execution(
    task_id: str,
    payload: AIExecutionCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> AIExecutionRead:
    execution = await AIExecutionService(session).start(
        organization_id=principal.organization_id, task_id=task_id, payload=payload
    )
    return AIExecutionRead.model_validate(execution)


@router.get(
    "/tasks/{task_id}/ai-executions",
    response_model=list[AIExecutionRead],
    summary="List AI executions for a task",
)
async def list_ai_executions(
    task_id: str, principal: PrincipalDep, session: DbSessionDep
) -> list[AIExecutionRead]:
    executions = await AIExecutionService(session).list_for_task(
        organization_id=principal.organization_id, task_id=task_id
    )
    return [AIExecutionRead.model_validate(item) for item in executions]


@router.patch(
    "/ai-executions/{execution_id}/complete",
    response_model=AIExecutionRead,
    summary="Record the result of an AI execution",
)
async def complete_ai_execution(
    execution_id: str,
    payload: AIExecutionComplete,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> AIExecutionRead:
    execution = await AIExecutionService(session).complete(
        organization_id=principal.organization_id,
        execution_id=execution_id,
        payload=payload,
    )
    return AIExecutionRead.model_validate(execution)


@router.post(
    "/tasks/{task_id}/approvals",
    response_model=ApprovalRead,
    status_code=status.HTTP_201_CREATED,
    summary="Request approval for a proposed action",
)
async def create_approval(
    task_id: str,
    payload: ApprovalCreate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> ApprovalRead:
    approval = await ApprovalService(session).create(
        organization_id=principal.organization_id,
        task_id=task_id,
        payload=payload,
        requested_by_user_id=principal.user_id,
    )
    return ApprovalRead.model_validate(approval)


@router.get("/approvals", response_model=list[ApprovalRead], summary="List approvals")
async def list_approvals(
    principal: PrincipalDep,
    session: DbSessionDep,
    status_filter: ApprovalStatus | None = Query(default=None, alias="status"),
    task_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ApprovalRead]:
    approvals = await ApprovalService(session).list(
        organization_id=principal.organization_id,
        status=status_filter,
        task_id=task_id,
        limit=limit,
        offset=offset,
    )
    return [ApprovalRead.model_validate(item) for item in approvals]


@router.get(
    "/approvals/{approval_id}", response_model=ApprovalRead, summary="Get an approval"
)
async def get_approval(
    approval_id: str, principal: PrincipalDep, session: DbSessionDep
) -> ApprovalRead:
    approval = await ApprovalService(session).get_or_404(
        organization_id=principal.organization_id, approval_id=approval_id
    )
    return ApprovalRead.model_validate(approval)


@router.post(
    "/approvals/{approval_id}/decision",
    response_model=ApprovalRead,
    summary="Approve or reject a proposed action",
)
async def decide_approval(
    approval_id: str,
    payload: ApprovalDecision,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> ApprovalRead:
    approval = await ApprovalService(session).decide(
        organization_id=principal.organization_id,
        approval_id=approval_id,
        payload=payload,
        decided_by_user_id=principal.user_id,
    )
    return ApprovalRead.model_validate(approval)


@router.post(
    "/approvals/{approval_id}/result",
    response_model=ApprovalRead,
    summary="Record execution and verification results",
)
async def record_approval_result(
    approval_id: str,
    payload: ApprovalResult,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> ApprovalRead:
    approval = await ApprovalService(session).record_result(
        organization_id=principal.organization_id,
        approval_id=approval_id,
        payload=payload,
    )
    return ApprovalRead.model_validate(approval)
