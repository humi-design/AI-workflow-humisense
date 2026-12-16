"""Work intake, task lifecycle, AI execution and approval services."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models.enums import (
    ActorType,
    AIExecutionStatus,
    ApprovalStatus,
    TaskStatus,
    WorkItemPriority,
    WorkItemStatus,
)
from app.models.integration import SourceEvent
from app.models.work import AIExecution, Approval, Task, TaskComment, WorkItem
from app.repositories.base import utcnow
from app.repositories.integration import SourceEventRepository
from app.repositories.work import (
    AIExecutionRepository,
    ApprovalRepository,
    TaskCommentRepository,
    TaskRepository,
    WorkItemRepository,
)
from app.schemas.integration import SourceEventWorkItemCreate
from app.schemas.work import (
    AIExecutionComplete,
    AIExecutionCreate,
    ApprovalCreate,
    ApprovalDecision,
    ApprovalEdit,
    ApprovalReassign,
    ApprovalResult,
    ApprovalRevision,
    TaskCommentCreate,
    TaskCreate,
    TaskUpdate,
    WorkItemCreate,
    WorkItemUpdate,
)
from app.services.operations import AuditService, NotificationService
from app.services.validation import (
    require_ai_execution,
    require_employee,
    require_source_event,
    require_task,
    require_user,
    require_work_item,
)

_TASK_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.NEW: {TaskStatus.CLASSIFIED, TaskStatus.CANCELLED},
    TaskStatus.CLASSIFIED: {TaskStatus.ASSIGNED, TaskStatus.CANCELLED},
    TaskStatus.ASSIGNED: {
        TaskStatus.AI_WORKING,
        TaskStatus.EMPLOYEE_REQUIRED,
        TaskStatus.AWAITING_APPROVAL,
        TaskStatus.CANCELLED,
    },
    TaskStatus.AI_WORKING: {
        TaskStatus.AI_PARTIALLY_COMPLETED,
        TaskStatus.AI_COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    },
    TaskStatus.AI_PARTIALLY_COMPLETED: {
        TaskStatus.AI_WORKING,
        TaskStatus.EMPLOYEE_REQUIRED,
        TaskStatus.AWAITING_APPROVAL,
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    },
    TaskStatus.AI_COMPLETED: {
        TaskStatus.AWAITING_APPROVAL,
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    },
    TaskStatus.EMPLOYEE_REQUIRED: {
        TaskStatus.ASSIGNED,
        TaskStatus.AWAITING_APPROVAL,
        TaskStatus.EXECUTING,
        TaskStatus.COMPLETED,
        TaskStatus.CANCELLED,
    },
    TaskStatus.AWAITING_APPROVAL: {
        TaskStatus.APPROVED,
        TaskStatus.REJECTED,
        TaskStatus.CANCELLED,
    },
    TaskStatus.APPROVED: {
        TaskStatus.AWAITING_APPROVAL,
        TaskStatus.EXECUTING,
        TaskStatus.COMPLETED,
        TaskStatus.REJECTED,
        TaskStatus.CANCELLED,
    },
    TaskStatus.EXECUTING: {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED},
    TaskStatus.COMPLETED: set(),
    TaskStatus.REJECTED: set(),
    TaskStatus.FAILED: {TaskStatus.AI_PARTIALLY_COMPLETED, TaskStatus.CANCELLED},
    TaskStatus.CANCELLED: set(),
}

_TERMINAL_TASK_STATUSES = {
    TaskStatus.COMPLETED,
    TaskStatus.REJECTED,
    TaskStatus.FAILED,
    TaskStatus.CANCELLED,
}


class WorkItemService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = WorkItemRepository(session)
        self.event_repo = SourceEventRepository(session)
        self.notifications = NotificationService(session)

    async def create(
        self,
        *,
        organization_id: str,
        payload: WorkItemCreate,
        created_by_user_id: str | None = None,
    ) -> WorkItem:
        existing = await self.repo.get_by_source(
            organization_id=organization_id,
            source=payload.source,
            source_record_id=payload.source_record_id,
        )
        if existing is not None:
            raise ConflictError("A work item already exists for this source record.")

        source_event = await require_source_event(
            self.session, organization_id=organization_id, event_id=payload.source_event_id
        )
        if source_event is not None and (
            source_event.source != payload.source
            or source_event.source_record_id != payload.source_record_id
        ):
            raise BadRequestError("The source event does not match the work item source.")

        await require_employee(
            self.session,
            organization_id=organization_id,
            employee_id=payload.assigned_employee_id,
        )
        await require_task(self.session, organization_id=organization_id, task_id=payload.task_id)
        values = payload.model_dump()
        created = await self.repo.add(
            WorkItem(
                organization_id=organization_id,
                created_by_user_id=created_by_user_id,
                **values,
            )
        )
        await self.notifications.notify_work_item_created(
            organization_id=organization_id,
            work_item=created,
            source_label=payload.source.replace("_", " ").title(),
        )
        return created

    async def create_from_event(
        self,
        *,
        organization_id: str,
        event: SourceEvent,
        payload: SourceEventWorkItemCreate,
    ) -> WorkItem:
        existing = await self.repo.get_by_source(
            organization_id=organization_id,
            source=event.source,
            source_record_id=event.source_record_id,
        )
        if existing is not None:
            return existing

        await require_employee(
            self.session,
            organization_id=organization_id,
            employee_id=payload.assigned_employee_id,
        )
        work_item = WorkItem(
            organization_id=organization_id,
            source=event.source,
            source_record_id=event.source_record_id,
            source_event_id=event.id,
            title=payload.title or event.event_type,
            description=payload.description,
            sender_name=payload.sender_name,
            sender_email=payload.sender_email,
            assigned_employee_id=payload.assigned_employee_id,
            priority=payload.priority,
            category=payload.category,
            due_at=payload.due_at,
            metadata_json={"source_event_payload": event.payload},
        )
        created = await self.repo.add(work_item)
        await self.event_repo.mark_processed(event)
        await self.notifications.notify_work_item_created(
            organization_id=organization_id,
            work_item=created,
            source_label=event.source.replace("_", " ").title(),
        )
        return created

    async def get_or_404(self, *, organization_id: str, work_item_id: str) -> WorkItem:
        item = await self.repo.get(organization_id=organization_id, entity_id=work_item_id)
        if item is None:
            raise NotFoundError("The work item was not found.")
        return item

    async def list(
        self,
        *,
        organization_id: str,
        status: WorkItemStatus | None = None,
        assigned_employee_id: str | None = None,
        priority: WorkItemPriority | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[WorkItem]:
        return await self.repo.list_filtered(
            organization_id=organization_id,
            status=status,
            assigned_employee_id=assigned_employee_id,
            priority=priority,
            limit=limit,
            offset=offset,
        )

    async def update(
        self, *, organization_id: str, work_item_id: str, payload: WorkItemUpdate
    ) -> WorkItem:
        item = await self.get_or_404(organization_id=organization_id, work_item_id=work_item_id)
        values = payload.model_dump(exclude_unset=True)
        if "assigned_employee_id" in values:
            await require_employee(
                self.session,
                organization_id=organization_id,
                employee_id=values["assigned_employee_id"],
            )
        if "task_id" in values:
            await require_task(
                self.session, organization_id=organization_id, task_id=values["task_id"]
            )
        return await self.repo.update(item, values)

    async def delete(self, *, organization_id: str, work_item_id: str) -> None:
        item = await self.get_or_404(organization_id=organization_id, work_item_id=work_item_id)
        await self.repo.soft_delete(item)


class TaskService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = TaskRepository(session)
        self.comments = TaskCommentRepository(session)
        self.audit = AuditService(session)
        self.notifications = NotificationService(session)

    async def create(
        self, *, organization_id: str, payload: TaskCreate, created_by_user_id: str
    ) -> Task:
        await require_user(
            self.session, organization_id=organization_id, user_id=created_by_user_id
        )
        await require_employee(
            self.session,
            organization_id=organization_id,
            employee_id=payload.assigned_employee_id,
        )
        await require_task(
            self.session, organization_id=organization_id, task_id=payload.parent_task_id
        )
        work_item = await require_work_item(
            self.session, organization_id=organization_id, work_item_id=payload.work_item_id
        )
        if work_item is not None and work_item.task_id is not None:
            raise ConflictError("The work item is already linked to a task.")

        values = payload.model_dump(exclude={"work_item_id"})
        task = await self.repo.add(
            Task(
                organization_id=organization_id,
                created_by_user_id=created_by_user_id,
                **values,
            )
        )
        if work_item is not None:
            work_item.task_id = task.id
            if work_item.status == WorkItemStatus.NEW:
                work_item.status = WorkItemStatus.TRIAGED
            await self.session.flush()
        if task.assigned_employee_id is not None:
            await self.notifications.notify_assignment(
                organization_id=organization_id,
                item_type="work_item" if work_item is not None else "task",
                item_id=work_item.id if work_item is not None else task.id,
                title=task.title,
                assigned_employee_id=task.assigned_employee_id,
                actor_user_id=created_by_user_id,
            )
        return task

    async def get_or_404(self, *, organization_id: str, task_id: str) -> Task:
        task = await self.repo.get(organization_id=organization_id, entity_id=task_id)
        if task is None:
            raise NotFoundError("The task was not found.")
        return task

    async def list(
        self,
        *,
        organization_id: str,
        status: TaskStatus | None = None,
        assigned_employee_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Task]:
        return await self.repo.list_filtered(
            organization_id=organization_id,
            status=status,
            assigned_employee_id=assigned_employee_id,
            limit=limit,
            offset=offset,
        )

    async def update(self, *, organization_id: str, task_id: str, payload: TaskUpdate) -> Task:
        task = await self.get_or_404(organization_id=organization_id, task_id=task_id)
        values = payload.model_dump(exclude_unset=True)
        if "assigned_employee_id" in values:
            await require_employee(
                self.session,
                organization_id=organization_id,
                employee_id=values["assigned_employee_id"],
            )
        return await self.repo.update(task, values)

    async def transition(self, *, organization_id: str, task_id: str, status: TaskStatus) -> Task:
        task = await self.get_or_404(organization_id=organization_id, task_id=task_id)
        return await self._transition(task, status)

    async def reopen(self, task: Task) -> Task:
        if task.status is not TaskStatus.FAILED:
            return task
        await self._transition(task, TaskStatus.AI_PARTIALLY_COMPLETED)
        task.completed_at = None
        await self.session.flush()
        return task

    async def _transition(self, task: Task, status: TaskStatus) -> Task:
        if task.status == status:
            return task
        allowed = _TASK_TRANSITIONS.get(task.status, set())
        if status not in allowed:
            raise ConflictError(
                f"Cannot move task from {task.status.value} to {status.value}.",
                details={"from": task.status.value, "to": status.value},
            )
        task.status = status
        if status in {TaskStatus.AI_WORKING, TaskStatus.EXECUTING} and task.started_at is None:
            task.started_at = utcnow()
        if status in _TERMINAL_TASK_STATUSES:
            task.completed_at = utcnow()
        await self.session.flush()
        await self.session.refresh(task)
        return task

    async def list_comments(self, *, organization_id: str, task_id: str) -> list[TaskComment]:
        await self.get_or_404(organization_id=organization_id, task_id=task_id)
        return await self.comments.list_for_task(organization_id=organization_id, task_id=task_id)

    async def add_comment(
        self,
        *,
        organization_id: str,
        task_id: str,
        payload: TaskCommentCreate,
        author_user_id: str,
    ) -> TaskComment:
        await self.get_or_404(organization_id=organization_id, task_id=task_id)
        await require_user(self.session, organization_id=organization_id, user_id=author_user_id)
        comment = await self.comments.add(
            TaskComment(
                organization_id=organization_id,
                task_id=task_id,
                author_user_id=author_user_id,
                body=payload.body,
                metadata_json=payload.metadata_json,
            )
        )
        await self.audit.record(
            organization_id=organization_id,
            action="task.comment_added",
            entity_type="task",
            entity_id=task_id,
            actor_user_id=author_user_id,
        )
        return comment

    async def delete(self, *, organization_id: str, task_id: str) -> None:
        task = await self.get_or_404(organization_id=organization_id, task_id=task_id)
        await self.repo.soft_delete(task)


class AIExecutionService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = AIExecutionRepository(session)
        self.task_service = TaskService(session)
        self.notifications = NotificationService(session)

    async def start(
        self, *, organization_id: str, task_id: str, payload: AIExecutionCreate
    ) -> AIExecution:
        task = await self.task_service.get_or_404(organization_id=organization_id, task_id=task_id)
        if task.status in _TERMINAL_TASK_STATUSES:
            raise ConflictError("AI execution cannot start for a closed task.")

        attempts = await self.repo.list_for_task(organization_id=organization_id, task_id=task_id)
        execution = await self.repo.add(
            AIExecution(
                organization_id=organization_id,
                task_id=task_id,
                provider=payload.provider,
                model=payload.model,
                execution_type=payload.execution_type,
                status=AIExecutionStatus.RUNNING,
                attempt=len(attempts) + 1,
                input_summary=payload.input_summary,
                trace_id=payload.trace_id,
                started_at=utcnow(),
                metadata_json=payload.metadata_json,
            )
        )
        await self.task_service._transition(task, TaskStatus.AI_WORKING)
        return execution

    async def complete(
        self, *, organization_id: str, execution_id: str, payload: AIExecutionComplete
    ) -> AIExecution:
        if payload.status not in {
            AIExecutionStatus.SUCCEEDED,
            AIExecutionStatus.FAILED,
            AIExecutionStatus.CANCELLED,
        }:
            raise BadRequestError("Execution can only complete as succeeded, failed or cancelled.")

        execution = await self.repo.get(organization_id=organization_id, entity_id=execution_id)
        if execution is None:
            raise NotFoundError("The AI execution was not found.")
        if execution.status in {
            AIExecutionStatus.SUCCEEDED,
            AIExecutionStatus.FAILED,
            AIExecutionStatus.CANCELLED,
        }:
            raise ConflictError("The AI execution is already closed.")

        execution.status = payload.status
        execution.output_summary = payload.output_summary
        execution.prompt_tokens = payload.prompt_tokens
        execution.completion_tokens = payload.completion_tokens
        execution.cost_micros = payload.cost_micros
        execution.error_code = payload.error_code
        execution.error_message = payload.error_message
        execution.completed_at = utcnow()
        if payload.metadata_json is not None:
            execution.metadata_json = payload.metadata_json
        await self.session.flush()

        task = await self.task_service.get_or_404(
            organization_id=organization_id, task_id=execution.task_id
        )
        target = {
            AIExecutionStatus.SUCCEEDED: TaskStatus.AI_COMPLETED,
            AIExecutionStatus.FAILED: TaskStatus.FAILED,
            AIExecutionStatus.CANCELLED: TaskStatus.CANCELLED,
        }[payload.status]
        await self.task_service._transition(task, target)
        await self.notifications.notify_ai_result(
            organization_id=organization_id,
            execution=execution,
            task_title=task.title,
            task_assigned_employee_id=task.assigned_employee_id,
            task_created_by_user_id=task.created_by_user_id,
        )
        await self.session.refresh(execution)
        return execution

    async def list_for_task(self, *, organization_id: str, task_id: str) -> list[AIExecution]:
        await self.task_service.get_or_404(organization_id=organization_id, task_id=task_id)
        return await self.repo.list_for_task(organization_id=organization_id, task_id=task_id)


class ApprovalService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = ApprovalRepository(session)
        self.task_service = TaskService(session)
        self.audit = AuditService(session)
        self.notifications = NotificationService(session)

    @staticmethod
    def parameters_hash(proposed_action: str, payload: dict[str, Any]) -> str:
        canonical = json.dumps(
            {"action": proposed_action, "parameters": payload},
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    async def _ensure_awaiting_approval(self, task: Task) -> None:
        if task.status is TaskStatus.AWAITING_APPROVAL:
            return
        if task.status in {TaskStatus.NEW, TaskStatus.CLASSIFIED}:
            if task.status is TaskStatus.NEW:
                await self.task_service._transition(task, TaskStatus.CLASSIFIED)
            await self.task_service._transition(task, TaskStatus.ASSIGNED)
        elif task.status is TaskStatus.AI_WORKING:
            await self.task_service._transition(task, TaskStatus.AI_PARTIALLY_COMPLETED)
        await self.task_service._transition(task, TaskStatus.AWAITING_APPROVAL)

    async def create(
        self,
        *,
        organization_id: str,
        task_id: str,
        payload: ApprovalCreate,
        requested_by_user_id: str,
    ) -> Approval:
        task = await self.task_service.get_or_404(organization_id=organization_id, task_id=task_id)
        await require_user(
            self.session,
            organization_id=organization_id,
            user_id=requested_by_user_id,
        )
        execution = await require_ai_execution(
            self.session,
            organization_id=organization_id,
            execution_id=payload.ai_execution_id,
        )
        if execution is not None and execution.task_id != task.id:
            raise BadRequestError("The AI execution belongs to a different task.")

        approval = await self.repo.add(
            Approval(
                organization_id=organization_id,
                task_id=task_id,
                ai_execution_id=payload.ai_execution_id,
                requested_by_user_id=requested_by_user_id,
                proposed_action=payload.proposed_action,
                target_type=payload.target_type,
                target_id=payload.target_id,
                change_summary=payload.change_summary,
                payload=payload.payload,
                version=1,
                parameters_hash=self.parameters_hash(payload.proposed_action, payload.payload),
                evidence_json=payload.evidence_json,
                expires_at=payload.expires_at,
            )
        )
        await self._ensure_awaiting_approval(task)
        await self.audit.record(
            organization_id=organization_id,
            action="approval.created",
            entity_type="approval",
            entity_id=approval.id,
            actor_user_id=requested_by_user_id,
            after={
                "status": approval.status.value,
                "version": approval.version,
                "parameters_hash": approval.parameters_hash,
            },
        )
        await self.notifications.notify_approval_requested(
            organization_id=organization_id,
            approval=approval,
            task_title=task.title,
            requested_by_user_id=requested_by_user_id,
        )
        return approval

    async def get_or_404(self, *, organization_id: str, approval_id: str) -> Approval:
        approval = await self.repo.get(organization_id=organization_id, entity_id=approval_id)
        if approval is None:
            raise NotFoundError("The approval was not found.")
        return approval

    async def list(
        self,
        *,
        organization_id: str,
        status: ApprovalStatus | None = None,
        task_id: str | None = None,
        target_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Approval]:
        return await self.repo.list_filtered(
            organization_id=organization_id,
            status=status,
            task_id=task_id,
            target_type=target_type,
            limit=limit,
            offset=offset,
        )

    async def edit(
        self,
        *,
        organization_id: str,
        approval_id: str,
        payload: ApprovalEdit,
        edited_by_user_id: str,
    ) -> Approval:
        approval = await self.get_or_404(organization_id=organization_id, approval_id=approval_id)
        if approval.executed_at is not None:
            raise ConflictError("An executed action cannot be edited.")
        if approval.status not in {ApprovalStatus.PENDING, ApprovalStatus.APPROVED}:
            raise ConflictError("Only a pending or approved action can be edited.")
        await require_user(self.session, organization_id=organization_id, user_id=edited_by_user_id)
        before = {
            "proposed_action": approval.proposed_action,
            "target_type": approval.target_type,
            "target_id": approval.target_id,
            "change_summary": approval.change_summary,
            "payload": approval.payload,
            "status": approval.status.value,
            "version": approval.version,
        }
        values = payload.model_dump(exclude_unset=True)
        edit_note = values.pop("edit_note", None)
        for field in ("proposed_action", "target_type", "target_id", "change_summary"):
            if field in values and values[field] is not None:
                setattr(approval, field, values[field])
        if values.get("payload") is not None:
            approval.payload = values["payload"]
        if values.get("evidence_json") is not None:
            approval.evidence_json = values["evidence_json"]
        previous_hash = approval.parameters_hash
        approval.parameters_hash = self.parameters_hash(
            approval.proposed_action, approval.payload or {}
        )
        target_changed = any(
            getattr(approval, field) != before[field]
            for field in ("target_type", "target_id", "change_summary")
        )
        invalidated = approval.status is ApprovalStatus.APPROVED and (
            approval.parameters_hash != previous_hash or target_changed
        )
        if invalidated:
            approval.status = ApprovalStatus.PENDING
            approval.decided_by_user_id = None
            approval.decided_at = None
            approval.decision_note = None
            approval.superseded_at = utcnow()
            task = await self.task_service.get_or_404(
                organization_id=organization_id, task_id=approval.task_id
            )
            if task.status is not TaskStatus.APPROVED:
                raise ConflictError("The linked task is not awaiting a decision.")
            await self.task_service._transition(task, TaskStatus.AWAITING_APPROVAL)
        approval.version += 1
        approval.edited_by_user_id = edited_by_user_id
        approval.edited_at = utcnow()
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="approval.edited",
            entity_type="approval",
            entity_id=approval.id,
            actor_user_id=edited_by_user_id,
            before=before,
            after={
                "proposed_action": approval.proposed_action,
                "payload": approval.payload,
                "status": approval.status.value,
                "version": approval.version,
                "parameters_hash": approval.parameters_hash,
                "invalidated_previous_decision": invalidated,
                "note": edit_note,
            },
        )
        if invalidated:
            await self.audit.record(
                organization_id=organization_id,
                action="approval.invalidated_by_material_change",
                entity_type="approval",
                entity_id=approval.id,
                actor_user_id=edited_by_user_id,
                after={"version": approval.version},
            )
        await self.session.refresh(approval)
        return approval

    async def request_revision(
        self,
        *,
        organization_id: str,
        approval_id: str,
        payload: ApprovalRevision,
        requested_by_user_id: str,
    ) -> Approval:
        approval = await self.get_or_404(organization_id=organization_id, approval_id=approval_id)
        if approval.status != ApprovalStatus.PENDING:
            raise ConflictError("Only a pending approval can request a revision.")
        if approval.expires_at is not None and approval.expires_at <= utcnow():
            raise ConflictError("The approval has expired.")
        await require_user(
            self.session, organization_id=organization_id, user_id=requested_by_user_id
        )
        approval.revision_requested_at = utcnow()
        approval.revision_note = payload.note
        approval.decision_note = payload.note
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="approval.revision_requested",
            entity_type="approval",
            entity_id=approval.id,
            actor_user_id=requested_by_user_id,
            after={"note": payload.note},
        )
        await self.notifications.notify_users(
            organization_id=organization_id,
            recipient_user_ids=[approval.requested_by_user_id],
            notification_type="approval_revision_requested",
            title="Approval revision requested",
            body=payload.note,
            entity_type="approval",
            entity_id=approval.id,
        )
        await self.session.refresh(approval)
        return approval

    async def reassign(
        self,
        *,
        organization_id: str,
        approval_id: str,
        payload: ApprovalReassign,
        reassigned_by_user_id: str,
    ) -> Approval:
        approval = await self.get_or_404(organization_id=organization_id, approval_id=approval_id)
        if approval.status != ApprovalStatus.PENDING:
            raise ConflictError("Only a pending approval can be reassigned.")
        if approval.expires_at is not None and approval.expires_at <= utcnow():
            raise ConflictError("The approval has expired.")
        if payload.user_id == approval.requested_by_user_id:
            raise BadRequestError("The requester cannot review their own approval.")
        await require_user(self.session, organization_id=organization_id, user_id=payload.user_id)
        approval.reassigned_to_user_id = payload.user_id
        approval.reassigned_at = utcnow()
        if payload.note:
            approval.decision_note = payload.note
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="approval.reassigned",
            entity_type="approval",
            entity_id=approval.id,
            actor_user_id=reassigned_by_user_id,
            after={"reassigned_to_user_id": payload.user_id, "note": payload.note},
        )
        await self.notifications.notify_users(
            organization_id=organization_id,
            recipient_user_ids=[payload.user_id],
            notification_type="approval_assigned",
            title="Approval assigned to you",
            body=approval.change_summary or approval.proposed_action,
            entity_type="approval",
            entity_id=approval.id,
        )
        await self.session.refresh(approval)
        return approval

    def verify_parameters(
        self, approval: Approval, proposed_action: str, payload: dict[str, Any]
    ) -> None:
        expected = approval.parameters_hash or self.parameters_hash(
            approval.proposed_action, approval.payload or {}
        )
        actual = self.parameters_hash(proposed_action, payload)
        if expected != actual:
            raise ForbiddenError(
                "The approved action parameters changed. A new approval is required."
            )

    async def decide(
        self,
        *,
        organization_id: str,
        approval_id: str,
        payload: ApprovalDecision,
        decided_by_user_id: str,
    ) -> Approval:
        if payload.status not in {ApprovalStatus.APPROVED, ApprovalStatus.REJECTED}:
            raise BadRequestError("An approval can only be approved or rejected.")

        approval = await self.get_or_404(organization_id=organization_id, approval_id=approval_id)
        if approval.status != ApprovalStatus.PENDING:
            raise ConflictError("The approval has already been decided.")
        if approval.expires_at is not None and approval.expires_at <= utcnow():
            approval.status = ApprovalStatus.EXPIRED
            await self.session.flush()
            await self.audit.record(
                organization_id=organization_id,
                action="approval.expired",
                entity_type="approval",
                entity_id=approval.id,
                actor_type=ActorType.SYSTEM,
            )
            raise ConflictError("The approval has expired.")
        if approval.requested_by_user_id == decided_by_user_id:
            raise ForbiddenError("The requester cannot decide their own approval.")
        if (
            approval.reassigned_to_user_id is not None
            and approval.reassigned_to_user_id != decided_by_user_id
        ):
            raise ForbiddenError("This approval is assigned to a different reviewer.")
        await require_user(
            self.session,
            organization_id=organization_id,
            user_id=decided_by_user_id,
        )

        approval.status = payload.status
        approval.decided_by_user_id = decided_by_user_id
        approval.decided_at = utcnow()
        approval.decision_note = payload.decision_note
        await self.session.flush()

        task = await self.task_service.get_or_404(
            organization_id=organization_id, task_id=approval.task_id
        )
        target = (
            TaskStatus.APPROVED
            if payload.status == ApprovalStatus.APPROVED
            else TaskStatus.REJECTED
        )
        if task.status is not target:
            await self.task_service._transition(task, target)
        await self.audit.record(
            organization_id=organization_id,
            action="approval.decided",
            entity_type="approval",
            entity_id=approval.id,
            actor_user_id=decided_by_user_id,
            after={"status": approval.status.value},
        )
        await self.notifications.notify_approval_decision(
            organization_id=organization_id, approval=approval, task_title=task.title
        )
        if payload.status is ApprovalStatus.APPROVED:
            await self._resume_workforce_after_approval(
                organization_id=organization_id,
                approval=approval,
                decided_by_user_id=decided_by_user_id,
            )
        else:
            await self._reject_workforce_action(
                organization_id=organization_id,
                approval=approval,
                decided_by_user_id=decided_by_user_id,
            )
        await self.session.refresh(approval)
        return approval

    async def _resume_workforce_after_approval(
        self,
        *,
        organization_id: str,
        approval: Approval,
        decided_by_user_id: str,
    ) -> None:
        run_id = (approval.payload or {}).get("workforce_run_id")
        if not run_id or approval.target_type != "agent_action":
            return
        from app.core.config import get_settings
        from app.services.workforce import WorkforceService

        run = await WorkforceService(self.session, settings=get_settings()).resume_after_approval(
            organization_id=organization_id,
            run_id=str(run_id),
            approval_id=approval.id,
            actor_user_id=decided_by_user_id,
        )
        await self.record_result(
            organization_id=organization_id,
            approval_id=approval.id,
            payload=ApprovalResult(
                execution_result={"workforce_run_id": run.id, "status": run.status},
                verification_result=run.verification_json or {},
            ),
        )

    async def _reject_workforce_action(
        self,
        *,
        organization_id: str,
        approval: Approval,
        decided_by_user_id: str,
    ) -> None:
        run_id = (approval.payload or {}).get("workforce_run_id")
        if not run_id or approval.target_type != "agent_action":
            return
        from app.core.config import get_settings
        from app.services.workforce import WorkforceService

        await WorkforceService(self.session, settings=get_settings()).mark_rejected(
            organization_id=organization_id,
            run_id=str(run_id),
            approval_id=approval.id,
            actor_user_id=decided_by_user_id,
        )

    async def expire_due(self, *, limit: int = 200) -> int:
        expired = await self.repo.list_expired(limit=limit)
        for approval in expired:
            approval.status = ApprovalStatus.EXPIRED
            approval.decided_at = utcnow()
            await self.audit.record(
                organization_id=approval.organization_id,
                action="approval.expired",
                entity_type="approval",
                entity_id=approval.id,
                actor_type=ActorType.SYSTEM,
            )
            run_id = (approval.payload or {}).get("workforce_run_id")
            if run_id and approval.target_type == "agent_action":
                from app.core.config import get_settings
                from app.services.workforce import WorkforceService

                try:
                    await WorkforceService(
                        self.session, settings=get_settings()
                    ).mark_approval_expired(
                        organization_id=approval.organization_id,
                        run_id=str(run_id),
                        approval_id=approval.id,
                    )
                except NotFoundError:
                    pass
        await self.session.flush()
        return len(expired)

    async def record_result(
        self,
        *,
        organization_id: str,
        approval_id: str,
        payload: ApprovalResult,
    ) -> Approval:
        approval = await self.get_or_404(organization_id=organization_id, approval_id=approval_id)
        if approval.status != ApprovalStatus.APPROVED:
            raise ConflictError("Only an approved action can record an execution result.")
        approval.execution_result = payload.execution_result
        approval.verification_result = payload.verification_result
        approval.executed_at = utcnow()
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="approval.result_recorded",
            entity_type="approval",
            entity_id=approval.id,
        )
        await self.session.refresh(approval)
        return approval
