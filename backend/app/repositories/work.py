"""Work item, task, AI execution and approval repositories."""

from __future__ import annotations

from sqlalchemy import func, select

from app.models.enums import (
    AIExecutionStatus,
    ApprovalStatus,
    TaskStatus,
    WorkItemPriority,
    WorkItemStatus,
)
from app.models.work import (
    AIExecution,
    Approval,
    InboxComment,
    Task,
    TaskComment,
    WorkItem,
)
from app.repositories.base import BaseRepository


class WorkItemRepository(BaseRepository[WorkItem]):
    model = WorkItem

    async def get_by_source(
        self, *, organization_id: str, source: str, source_record_id: str
    ) -> WorkItem | None:
        stmt = select(WorkItem).where(
            *self._scoped_where(organization_id),
            WorkItem.source == source,
            WorkItem.source_record_id == source_record_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_task_id(self, *, organization_id: str, task_id: str) -> WorkItem | None:
        stmt = select(WorkItem).where(
            *self._scoped_where(organization_id),
            WorkItem.task_id == task_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_filtered(
        self,
        *,
        organization_id: str,
        status: WorkItemStatus | None = None,
        assigned_employee_id: str | None = None,
        priority: WorkItemPriority | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[WorkItem]:
        conditions = self._scoped_where(organization_id)
        if status is not None:
            conditions.append(WorkItem.status == status)
        if assigned_employee_id is not None:
            conditions.append(WorkItem.assigned_employee_id == assigned_employee_id)
        if priority is not None:
            conditions.append(WorkItem.priority == priority)
        stmt = (
            select(WorkItem)
            .where(*conditions)
            .order_by(WorkItem.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class TaskRepository(BaseRepository[Task]):
    model = Task

    async def list_filtered(
        self,
        *,
        organization_id: str,
        status: TaskStatus | None = None,
        assigned_employee_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Task]:
        conditions = self._scoped_where(organization_id)
        if status is not None:
            conditions.append(Task.status == status)
        if assigned_employee_id is not None:
            conditions.append(Task.assigned_employee_id == assigned_employee_id)
        stmt = (
            select(Task)
            .where(*conditions)
            .order_by(Task.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_standalone(
        self, *, organization_id: str, limit: int = 500, offset: int = 0
    ) -> list[Task]:
        stmt = (
            select(Task)
            .outerjoin(WorkItem, WorkItem.task_id == Task.id)
            .where(
                *self._scoped_where(organization_id),
                WorkItem.id.is_(None),
            )
            .order_by(Task.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_for_work_item(self, *, organization_id: str, work_item_id: str) -> Task | None:
        stmt = (
            select(Task)
            .join(WorkItem, WorkItem.task_id == Task.id)
            .where(
                *self._scoped_where(organization_id),
                WorkItem.organization_id == organization_id,
                WorkItem.id == work_item_id,
                WorkItem.deleted_at.is_(None),
            )
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()


class AIExecutionRepository(BaseRepository[AIExecution]):
    model = AIExecution

    async def list_for_task(self, *, organization_id: str, task_id: str) -> list[AIExecution]:
        stmt = (
            select(AIExecution)
            .where(
                self._tenant_clause(organization_id),
                AIExecution.task_id == task_id,
            )
            .order_by(AIExecution.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_filtered(
        self,
        *,
        organization_id: str,
        status: AIExecutionStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AIExecution]:
        conditions = [self._tenant_clause(organization_id)]
        if status is not None:
            conditions.append(AIExecution.status == status)
        stmt = (
            select(AIExecution)
            .where(*conditions)
            .order_by(AIExecution.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class ApprovalRepository(BaseRepository[Approval]):
    model = Approval

    async def list_filtered(
        self,
        *,
        organization_id: str,
        status: ApprovalStatus | None = None,
        task_id: str | None = None,
        target_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Approval]:
        conditions = [self._tenant_clause(organization_id)]
        if status is not None:
            conditions.append(Approval.status == status)
        if task_id is not None:
            conditions.append(Approval.task_id == task_id)
        if target_type is not None:
            conditions.append(Approval.target_type == target_type)
        stmt = (
            select(Approval)
            .where(*conditions)
            .order_by(Approval.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_pending(self, *, organization_id: str) -> list[Approval]:
        return await self.list_filtered(
            organization_id=organization_id, status=ApprovalStatus.PENDING
        )

    async def list_expired(self, *, limit: int = 200) -> list[Approval]:
        stmt = (
            select(Approval)
            .where(
                Approval.status == ApprovalStatus.PENDING,
                Approval.expires_at.is_not(None),
                Approval.expires_at <= func.now(),
            )
            .order_by(Approval.expires_at.asc())
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class TaskCommentRepository(BaseRepository[TaskComment]):
    model = TaskComment

    async def list_for_task(self, *, organization_id: str, task_id: str) -> list[TaskComment]:
        stmt = (
            select(TaskComment)
            .where(
                self._tenant_clause(organization_id),
                TaskComment.task_id == task_id,
            )
            .order_by(TaskComment.created_at.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())


class InboxCommentRepository(BaseRepository[InboxComment]):
    model = InboxComment

    async def list_for_item(
        self, *, organization_id: str, item_type: str, item_id: str
    ) -> list[InboxComment]:
        stmt = (
            select(InboxComment)
            .where(
                *self._scoped_where(organization_id),
                InboxComment.item_type == item_type,
                InboxComment.item_id == item_id,
            )
            .order_by(InboxComment.created_at.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())
