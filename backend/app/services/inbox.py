"""Unified Inbox aggregation, filtering and audited actions.

The inbox is a read model over existing work items, tasks, anomalies, documents
and Copilot investigations. It never duplicates those records. Actions are
routed to the owning entity so there is one source of truth per item.
"""

from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.models.collaboration import Document
from app.models.copilot import CopilotInvestigation
from app.models.enums import (
    AnomalyStatus,
    ApprovalStatus,
    TaskStatus,
    WorkItemPriority,
    WorkItemStatus,
)
from app.models.industrial import Anomaly, IndustrialTag, Machine, Recommendation
from app.models.people import Employee
from app.models.user import User
from app.models.work import AIExecution, Approval, InboxComment, Task, TaskComment, WorkItem
from app.repositories.base import utcnow
from app.repositories.collaboration import DocumentRepository
from app.repositories.copilot import (
    CopilotInvestigationRepository,
    CopilotRecommendationRepository,
)
from app.repositories.industrial import AnomalyRepository
from app.repositories.integration import SourceEventRepository
from app.repositories.operations import AuditEventRepository
from app.repositories.people import EmployeeRepository
from app.repositories.work import (
    AIExecutionRepository,
    ApprovalRepository,
    InboxCommentRepository,
    TaskCommentRepository,
    TaskRepository,
    WorkItemRepository,
)
from app.schemas.inbox import (
    InboxAIExecutionRead,
    InboxApprovalRead,
    InboxAuditRead,
    InboxCategory,
    InboxCommentCreate,
    InboxCommentRead,
    InboxDocumentRead,
    InboxItemDetailRead,
    InboxItemRead,
    InboxItemType,
    InboxPageRead,
    InboxPollRead,
    InboxPriorityUpdate,
    InboxRecommendationRead,
    InboxSort,
    InboxSortDirection,
    InboxSourceGroup,
    InboxStatusUpdate,
    InboxWorkItemCreate,
)
from app.schemas.work import WorkItemCreate
from app.services.operations import AuditService, NotificationService
from app.services.validation import require_employee
from app.services.work import TaskService, WorkItemService

_SOURCE_LABELS = {
    "email": "Email",
    "whatsapp_business": "WhatsApp Business",
    "teams": "Microsoft Teams",
    "slack": "Slack",
    "canary": "Canary",
    "erp": "ERP",
    "crm": "CRM",
    "internal_task": "Internal task",
    "ai_task": "AI task",
    "copilot": "Industrial Copilot",
    "document": "Uploaded document",
    "industrial_alert": "Industrial alert",
    "custom": "Custom integration",
    "manual": "Manual",
    "mqtt": "MQTT",
    "opcua": "OPC-UA",
    "webhook": "Webhook",
    "csv": "CSV upload",
    "demo": "Demo data",
}

_WORK_ITEM_TRANSITIONS: dict[WorkItemStatus, set[WorkItemStatus]] = {
    WorkItemStatus.NEW: {
        WorkItemStatus.TRIAGED,
        WorkItemStatus.IN_PROGRESS,
        WorkItemStatus.BLOCKED,
        WorkItemStatus.AWAITING_APPROVAL,
        WorkItemStatus.COMPLETED,
        WorkItemStatus.REJECTED,
        WorkItemStatus.CANCELLED,
    },
    WorkItemStatus.TRIAGED: {
        WorkItemStatus.IN_PROGRESS,
        WorkItemStatus.BLOCKED,
        WorkItemStatus.AWAITING_APPROVAL,
        WorkItemStatus.COMPLETED,
        WorkItemStatus.REJECTED,
        WorkItemStatus.CANCELLED,
    },
    WorkItemStatus.IN_PROGRESS: {
        WorkItemStatus.BLOCKED,
        WorkItemStatus.AWAITING_APPROVAL,
        WorkItemStatus.COMPLETED,
        WorkItemStatus.REJECTED,
        WorkItemStatus.CANCELLED,
    },
    WorkItemStatus.BLOCKED: {
        WorkItemStatus.IN_PROGRESS,
        WorkItemStatus.COMPLETED,
        WorkItemStatus.REJECTED,
        WorkItemStatus.CANCELLED,
    },
    WorkItemStatus.AWAITING_APPROVAL: {
        WorkItemStatus.IN_PROGRESS,
        WorkItemStatus.COMPLETED,
        WorkItemStatus.REJECTED,
        WorkItemStatus.CANCELLED,
    },
    WorkItemStatus.COMPLETED: set(),
    WorkItemStatus.REJECTED: set(),
    WorkItemStatus.CANCELLED: set(),
}

_ANOMALY_TRANSITIONS: dict[AnomalyStatus, set[AnomalyStatus]] = {
    AnomalyStatus.OPEN: {
        AnomalyStatus.ACKNOWLEDGED,
        AnomalyStatus.RESOLVED,
        AnomalyStatus.DISMISSED,
    },
    AnomalyStatus.ACKNOWLEDGED: {
        AnomalyStatus.OPEN,
        AnomalyStatus.RESOLVED,
        AnomalyStatus.DISMISSED,
    },
    AnomalyStatus.RESOLVED: {AnomalyStatus.OPEN},
    AnomalyStatus.DISMISSED: {AnomalyStatus.OPEN},
}

_WORK_ITEM_TERMINAL = {
    WorkItemStatus.COMPLETED,
    WorkItemStatus.REJECTED,
    WorkItemStatus.CANCELLED,
}
_TASK_TERMINAL = {
    TaskStatus.COMPLETED,
    TaskStatus.REJECTED,
    TaskStatus.FAILED,
    TaskStatus.CANCELLED,
}
_ANOMALY_TERMINAL = {AnomalyStatus.RESOLVED, AnomalyStatus.DISMISSED}
_INDUSTRIAL_SOURCES = {"canary", "industrial_alert", "ml", "mqtt", "opcua"}
_SOURCE_GROUPS: dict[InboxSourceGroup, set[str]] = {
    InboxSourceGroup.EMAIL: {"email"},
    InboxSourceGroup.TEAMS: {"teams"},
    InboxSourceGroup.SLACK: {"slack"},
    InboxSourceGroup.WHATSAPP: {"whatsapp_business"},
    InboxSourceGroup.PRODUCTION: _INDUSTRIAL_SOURCES,
    InboxSourceGroup.AI_WORKFORCE: {"ai_task", "ai_workforce", "workforce", "copilot"},
}


@dataclass
class _InboxContext:
    current_employee_id: str | None = None
    work_items: list[WorkItem] = field(default_factory=list)
    tasks: list[Task] = field(default_factory=list)
    anomalies: list[Anomaly] = field(default_factory=list)
    unlinked_documents: list[Document] = field(default_factory=list)
    investigations: list[CopilotInvestigation] = field(default_factory=list)
    employees: dict[str, Employee] = field(default_factory=dict)
    users: dict[str, User] = field(default_factory=dict)
    tasks_by_id: dict[str, Task] = field(default_factory=dict)
    approvals_by_task: dict[str, list[Approval]] = field(default_factory=dict)
    executions_by_task: dict[str, list[AIExecution]] = field(default_factory=dict)
    documents_by_work_item: dict[str, list[Document]] = field(default_factory=dict)
    documents_by_task: dict[str, list[Document]] = field(default_factory=dict)
    machines: dict[str, Machine] = field(default_factory=dict)
    tags: dict[str, IndustrialTag] = field(default_factory=dict)


class InboxService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.work_items = WorkItemRepository(session)
        self.tasks = TaskRepository(session)
        self.anomalies = AnomalyRepository(session)
        self.documents = DocumentRepository(session)
        self.investigations = CopilotInvestigationRepository(session)
        self.inbox_comments = InboxCommentRepository(session)
        self.task_comments = TaskCommentRepository(session)
        self.approvals = ApprovalRepository(session)
        self.executions = AIExecutionRepository(session)
        self.employees = EmployeeRepository(session)
        self.audit = AuditService(session)
        self.notifications = NotificationService(session)
        self.source_events = SourceEventRepository(session)
        self.audit_events = AuditEventRepository(session)

    async def list_items(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        category: InboxCategory = InboxCategory.ALL,
        query: str | None = None,
        source: str | None = None,
        source_group: InboxSourceGroup = InboxSourceGroup.ALL,
        priority: WorkItemPriority | None = None,
        status: str | None = None,
        assigned_employee_id: str | None = None,
        sort: InboxSort = InboxSort.RECEIVED,
        direction: InboxSortDirection = InboxSortDirection.DESC,
        limit: int = 25,
        offset: int = 0,
    ) -> InboxPageRead:
        context = await self._load_context(
            organization_id=organization_id, user_id=user_id, permissions=permissions
        )
        items = self._build_items(context)
        filtered = [
            item
            for item in items
            if self._matches(
                item,
                query=query,
                source=source,
                source_group=source_group,
                priority=priority,
                status=status,
                assigned_employee_id=assigned_employee_id,
                current_employee_id=context.current_employee_id,
            )
        ]
        counts = self._counts(filtered)
        if category is not InboxCategory.ALL:
            filtered = [item for item in filtered if category in item.categories]
        ordered = self._sort(filtered, sort=sort, direction=direction)
        total = len(ordered)
        page = ordered[offset : offset + limit]
        return InboxPageRead(
            items=page,
            total=total,
            limit=limit,
            offset=offset,
            counts=counts,
            revision=self._revision(items),
            generated_at=utcnow(),
        )

    async def poll(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> InboxPollRead:
        context = await self._load_context(
            organization_id=organization_id, user_id=user_id, permissions=permissions
        )
        items = self._build_items(context)
        latest = max((item.updated_at for item in items), default=None)
        return InboxPollRead(
            revision=self._revision(items),
            counts=self._counts(items),
            source_counts=dict(Counter(item.source for item in items)),
            status_counts=dict(Counter(item.status for item in items)),
            current_employee_id=context.current_employee_id,
            latest_updated_at=latest,
            generated_at=utcnow(),
        )

    async def get_detail(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        item_type: InboxItemType,
        item_id: str,
    ) -> InboxItemDetailRead:
        await self._get_entity(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=item_type,
            item_id=item_id,
        )
        context = await self._load_context(
            organization_id=organization_id, user_id=user_id, permissions=permissions
        )
        item = next(
            (
                candidate
                for candidate in self._build_items(context)
                if candidate.item_type is item_type and candidate.item_id == item_id
            ),
            None,
        )
        if item is None:
            raise NotFoundError("The inbox item was not found.")

        comments = await self._comments(organization_id=organization_id, item=item, context=context)
        ai_executions: list[InboxAIExecutionRead] = []
        approvals: list[InboxApprovalRead] = []
        if item.task_id:
            ai_executions = [
                self._execution_read(execution)
                for execution in await self.executions.list_for_task(
                    organization_id=organization_id, task_id=item.task_id
                )
            ]
            approvals = [
                self._approval_read(approval, context)
                for approval in await self.approvals.list_filtered(
                    organization_id=organization_id, task_id=item.task_id, limit=100
                )
            ]

        documents: list[InboxDocumentRead] = []
        if item.work_item_id:
            documents = [
                self._document_read(document)
                for document in await self.documents.list_for_work_item(
                    organization_id=organization_id, work_item_id=item.work_item_id
                )
            ]
        if item.task_id:
            task_documents = await self.documents.list_for_task(
                organization_id=organization_id, task_id=item.task_id
            )
            seen = {document.id for document in documents}
            documents.extend(
                self._document_read(document)
                for document in task_documents
                if document.id not in seen
            )
        if item.document_id and not documents:
            document = await self.documents.get(
                organization_id=organization_id, entity_id=item.document_id
            )
            if document is not None:
                documents = [self._document_read(document)]

        recommendations: list[InboxRecommendationRead] = []
        if item.anomaly_id:
            rows = (
                (
                    await self.session.execute(
                        select(Recommendation)
                        .where(
                            Recommendation.organization_id == organization_id,
                            Recommendation.anomaly_id == item.anomaly_id,
                        )
                        .order_by(Recommendation.created_at.desc())
                        .limit(50)
                    )
                )
                .scalars()
                .all()
            )
            recommendations = [
                InboxRecommendationRead(
                    id=row.id,
                    title=row.title,
                    description=row.description or "",
                    status=row.status.value,
                    priority=row.priority.value,
                    created_at=row.created_at,
                )
                for row in rows
            ]
        if item.investigation_id:
            rows = await CopilotRecommendationRepository(self.session).list_for_investigation(
                organization_id=organization_id, investigation_id=item.investigation_id
            )
            recommendations = [
                InboxRecommendationRead(
                    id=row.id,
                    title=row.title,
                    description=row.description,
                    status=row.status,
                    priority=row.priority,
                    approval_required=row.approval_required,
                    created_at=row.created_at,
                )
                for row in rows
            ]

        audit_rows = await self.audit_events.list_filtered(
            organization_id=organization_id,
            entity_type=item.item_type.value,
            entity_id=item.item_id,
            limit=50,
        )
        if item.task_id and item.task_id != item.item_id:
            audit_rows += await self.audit_events.list_filtered(
                organization_id=organization_id,
                entity_type="task",
                entity_id=item.task_id,
                limit=50,
            )
            audit_rows.sort(key=lambda event: (event.occurred_at, event.id))
            audit_rows = audit_rows[-50:]
        audit_events = [
            InboxAuditRead(
                id=event.id,
                action=event.action,
                actor_user_id=event.actor_user_id,
                actor_type=event.actor_type.value,
                result=event.result,
                occurred_at=event.occurred_at,
                before=event.before,
                after=event.after,
            )
            for event in audit_rows
        ]

        source_event = None
        if item.work_item_id:
            work_item = await self.work_items.get(
                organization_id=organization_id, entity_id=item.work_item_id
            )
            if work_item is not None and work_item.source_event_id:
                event = await self.source_events.get(
                    organization_id=organization_id, entity_id=work_item.source_event_id
                )
                if event is not None:
                    source_event = {
                        "id": event.id,
                        "source": event.source,
                        "source_record_id": event.source_record_id,
                        "event_type": event.event_type,
                        "occurred_at": event.occurred_at.isoformat(),
                        "payload": event.payload,
                    }

        anomaly = None
        if item.anomaly_id:
            row = await self.anomalies.get(
                organization_id=organization_id, entity_id=item.anomaly_id
            )
            if row is not None:
                anomaly = {
                    "id": row.id,
                    "anomaly_type": row.anomaly_type,
                    "severity": row.severity.value,
                    "priority": row.priority.value,
                    "score": row.score,
                    "status": row.status.value,
                    "description": row.description,
                    "detected_at": row.detected_at.isoformat(),
                    "machine_id": row.machine_id,
                    "tag_id": row.tag_id,
                    "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
                }

        investigation = None
        if item.investigation_id:
            row = await self.investigations.get(
                organization_id=organization_id, entity_id=item.investigation_id
            )
            if row is not None:
                investigation = {
                    "id": row.id,
                    "question": row.question,
                    "intent": row.intent,
                    "status": row.status,
                    "summary": row.summary,
                    "confidence": row.confidence,
                    "synthetic": row.synthetic,
                    "model_provider": row.model_provider,
                    "model_name": row.model_name,
                    "created_at": row.created_at.isoformat(),
                }

        return InboxItemDetailRead(
            item=item,
            allowed_statuses=self._allowed_statuses(item_type),
            comments=comments,
            ai_executions=ai_executions,
            approvals=approvals,
            documents=documents,
            recommendations=recommendations,
            audit_events=audit_events,
            source_event=source_event,
            anomaly=anomaly,
            investigation=investigation,
        )

    async def create_work_item(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        payload: InboxWorkItemCreate,
    ) -> InboxItemRead:
        source_record_id = payload.source_record_id or f"inbox-{uuid.uuid4().hex}"
        work_item = await WorkItemService(self.session).create(
            organization_id=organization_id,
            created_by_user_id=user_id,
            payload=WorkItemCreate(
                source=payload.source,
                source_record_id=source_record_id,
                title=payload.title,
                description=payload.description,
                sender_name=payload.sender_name,
                sender_email=payload.sender_email,
                assigned_employee_id=payload.assigned_employee_id,
                priority=payload.priority,
                category=payload.category,
                due_at=payload.due_at,
                original_source_reference=payload.original_source_reference,
                metadata_json=payload.metadata_json,
            ),
        )
        await self.audit.record(
            organization_id=organization_id,
            action="inbox.item_created",
            entity_type=InboxItemType.WORK_ITEM.value,
            entity_id=work_item.id,
            actor_user_id=user_id,
            after={
                "source": work_item.source,
                "priority": work_item.priority.value,
                "status": work_item.status.value,
            },
        )
        return await self._item_after(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=InboxItemType.WORK_ITEM,
            item_id=work_item.id,
        )

    async def assign_item(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        item_type: InboxItemType,
        item_id: str,
        assigned_employee_id: str | None,
    ) -> InboxItemRead:
        employee = await require_employee(
            self.session, organization_id=organization_id, employee_id=assigned_employee_id
        )
        entity = await self._get_entity(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=item_type,
            item_id=item_id,
        )
        before = self._assignment_value(entity, item_type)
        title = self._title_value(entity, item_type)
        if item_type is InboxItemType.WORK_ITEM:
            work_item = entity
            work_item.assigned_employee_id = assigned_employee_id
            if work_item.task_id:
                task = await self.tasks.get(
                    organization_id=organization_id, entity_id=work_item.task_id
                )
                if task is not None:
                    task.assigned_employee_id = assigned_employee_id
        elif item_type is InboxItemType.TASK:
            task = entity
            task.assigned_employee_id = assigned_employee_id
            linked = await self.work_items.get_by_task_id(
                organization_id=organization_id, task_id=task.id
            )
            if linked is not None:
                linked.assigned_employee_id = assigned_employee_id
        elif item_type is InboxItemType.ANOMALY:
            entity.assigned_employee_id = assigned_employee_id
        else:
            raise BadRequestError("This item type cannot be assigned.")
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="inbox.item_assigned",
            entity_type=item_type.value,
            entity_id=item_id,
            actor_user_id=user_id,
            before={"assigned_employee_id": before},
            after={
                "assigned_employee_id": assigned_employee_id,
                "assigned_employee_name": self._employee_name(employee),
            },
        )
        await self.notifications.notify_assignment(
            organization_id=organization_id,
            item_type=item_type.value,
            item_id=item_id,
            title=title,
            assigned_employee_id=assigned_employee_id,
            actor_user_id=user_id,
        )
        return await self._item_after(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=item_type,
            item_id=item_id,
        )

    async def set_priority(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        item_type: InboxItemType,
        item_id: str,
        payload: InboxPriorityUpdate,
    ) -> InboxItemRead:
        entity = await self._get_entity(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=item_type,
            item_id=item_id,
        )
        before = self._priority_value(entity, item_type)
        if item_type is InboxItemType.WORK_ITEM:
            entity.priority = payload.priority
            if entity.task_id:
                task = await self.tasks.get(
                    organization_id=organization_id, entity_id=entity.task_id
                )
                if task is not None:
                    task.priority = payload.priority
        elif item_type is InboxItemType.TASK:
            entity.priority = payload.priority
            linked = await self.work_items.get_by_task_id(
                organization_id=organization_id, task_id=entity.id
            )
            if linked is not None:
                linked.priority = payload.priority
        elif item_type is InboxItemType.ANOMALY:
            entity.priority = payload.priority
        else:
            raise BadRequestError("This item type cannot change priority.")
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="inbox.priority_changed",
            entity_type=item_type.value,
            entity_id=item_id,
            actor_user_id=user_id,
            before={"priority": before.value},
            after={"priority": payload.priority.value},
        )
        return await self._item_after(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=item_type,
            item_id=item_id,
        )

    async def change_status(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        item_type: InboxItemType,
        item_id: str,
        payload: InboxStatusUpdate,
    ) -> InboxItemRead:
        entity = await self._get_entity(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=item_type,
            item_id=item_id,
        )
        if item_type is InboxItemType.WORK_ITEM:
            target = self._parse_status(WorkItemStatus, payload.status)
            if target not in _WORK_ITEM_TRANSITIONS.get(entity.status, set()):
                raise ConflictError(
                    f"Cannot move work from {entity.status.value} to {target.value}.",
                    details={"from": entity.status.value, "to": target.value},
                )
            before = entity.status.value
            entity.status = target
            if target in _WORK_ITEM_TERMINAL:
                entity.resolved_at = utcnow()
                entity.resolved_by_user_id = user_id
            elif entity.resolved_at is not None:
                entity.resolved_at = None
                entity.resolved_by_user_id = None
            await self._sync_task_for_work_item_status(
                organization_id=organization_id, work_item=entity, target=target
            )
        elif item_type is InboxItemType.TASK:
            target = self._parse_status(TaskStatus, payload.status)
            before = entity.status.value
            entity = await TaskService(self.session).transition(
                organization_id=organization_id, task_id=item_id, status=target
            )
            await self._sync_work_item_from_task(
                organization_id=organization_id, task=entity, target=target
            )
        elif item_type is InboxItemType.ANOMALY:
            target = self._parse_status(AnomalyStatus, payload.status)
            if target not in _ANOMALY_TRANSITIONS.get(entity.status, set()):
                raise ConflictError(
                    f"Cannot move alert from {entity.status.value} to {target.value}.",
                    details={"from": entity.status.value, "to": target.value},
                )
            before = entity.status.value
            entity.status = target
            if target in _ANOMALY_TERMINAL:
                entity.resolved_at = utcnow()
                entity.resolved_by_user_id = user_id
            else:
                entity.resolved_at = None
                entity.resolved_by_user_id = None
        else:
            raise BadRequestError("This item type cannot change status.")
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="inbox.status_changed",
            entity_type=item_type.value,
            entity_id=item_id,
            actor_user_id=user_id,
            before={"status": before},
            after={"status": payload.status, "note": payload.note},
        )
        return await self._item_after(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=item_type,
            item_id=item_id,
        )

    async def resolve_item(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        item_type: InboxItemType,
        item_id: str,
        note: str | None,
    ) -> InboxItemRead:
        entity = await self._get_entity(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=item_type,
            item_id=item_id,
        )
        before = self._status_value(entity, item_type)
        if item_type is InboxItemType.WORK_ITEM:
            entity.status = WorkItemStatus.COMPLETED
            entity.resolved_at = utcnow()
            entity.resolved_by_user_id = user_id
            await self._sync_task_for_work_item_status(
                organization_id=organization_id,
                work_item=entity,
                target=WorkItemStatus.COMPLETED,
            )
        elif item_type is InboxItemType.TASK:
            entity.status = TaskStatus.COMPLETED
            entity.completed_at = utcnow()
            await self._sync_work_item_from_task(
                organization_id=organization_id, task=entity, target=TaskStatus.COMPLETED
            )
        elif item_type is InboxItemType.ANOMALY:
            entity.status = AnomalyStatus.RESOLVED
            entity.resolved_at = utcnow()
            entity.resolved_by_user_id = user_id
        else:
            raise BadRequestError("This item type cannot be resolved.")
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="inbox.item_resolved",
            entity_type=item_type.value,
            entity_id=item_id,
            actor_user_id=user_id,
            before={"status": before},
            after={"status": "completed", "note": note},
        )
        return await self._item_after(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=item_type,
            item_id=item_id,
        )

    async def reopen_item(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        item_type: InboxItemType,
        item_id: str,
        note: str | None,
    ) -> InboxItemRead:
        entity = await self._get_entity(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=item_type,
            item_id=item_id,
        )
        before = self._status_value(entity, item_type)
        if item_type is InboxItemType.WORK_ITEM:
            entity.status = WorkItemStatus.NEW
            entity.resolved_at = None
            entity.resolved_by_user_id = None
            await self._sync_task_for_work_item_status(
                organization_id=organization_id,
                work_item=entity,
                target=WorkItemStatus.NEW,
            )
        elif item_type is InboxItemType.TASK:
            entity.status = TaskStatus.NEW
            entity.completed_at = None
            await self._sync_work_item_from_task(
                organization_id=organization_id, task=entity, target=TaskStatus.NEW
            )
        elif item_type is InboxItemType.ANOMALY:
            entity.status = AnomalyStatus.OPEN
            entity.resolved_at = None
            entity.resolved_by_user_id = None
        else:
            raise BadRequestError("This item type cannot be reopened.")
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="inbox.item_reopened",
            entity_type=item_type.value,
            entity_id=item_id,
            actor_user_id=user_id,
            before={"status": before},
            after={"status": "new", "note": note},
        )
        return await self._item_after(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=item_type,
            item_id=item_id,
        )

    async def add_comment(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        item_type: InboxItemType,
        item_id: str,
        payload: InboxCommentCreate,
    ) -> InboxCommentRead:
        entity = await self._get_entity(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=item_type,
            item_id=item_id,
        )
        task_id = self._task_id_for_entity(entity, item_type)
        if task_id is not None:
            comment = await self.task_comments.add(
                TaskComment(
                    organization_id=organization_id,
                    task_id=task_id,
                    author_user_id=user_id,
                    body=payload.body,
                    metadata_json=payload.metadata_json,
                )
            )
            source = "task"
        else:
            comment = await self.inbox_comments.add(
                InboxComment(
                    organization_id=organization_id,
                    item_type=item_type.value,
                    item_id=item_id,
                    author_user_id=user_id,
                    body=payload.body,
                    metadata_json=payload.metadata_json,
                )
            )
            source = "inbox"
        await self.audit.record(
            organization_id=organization_id,
            action="inbox.comment_added",
            entity_type=item_type.value,
            entity_id=item_id,
            actor_user_id=user_id,
            after={"comment_id": comment.id},
        )
        return InboxCommentRead(
            id=comment.id,
            item_type=item_type.value,
            item_id=item_id,
            author_user_id=comment.author_user_id,
            author_name=await self._resolve_user_name(comment.author_user_id),
            body=comment.body,
            source=source,
            created_at=comment.created_at,
            metadata_json=comment.metadata_json,
        )

    async def _item_after(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        item_type: InboxItemType,
        item_id: str,
    ) -> InboxItemRead:
        detail = await self.get_detail(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            item_type=item_type,
            item_id=item_id,
        )
        return detail.item

    async def _get_entity(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        item_type: InboxItemType,
        item_id: str,
    ) -> Any:
        if item_type is InboxItemType.WORK_ITEM:
            entity = await self.work_items.get(organization_id=organization_id, entity_id=item_id)
        elif item_type is InboxItemType.TASK:
            entity = await self.tasks.get(organization_id=organization_id, entity_id=item_id)
        elif item_type is InboxItemType.ANOMALY:
            if "industrial.read" not in permissions:
                raise NotFoundError("The inbox item was not found.")
            entity = await self.anomalies.get(organization_id=organization_id, entity_id=item_id)
        elif item_type is InboxItemType.DOCUMENT:
            entity = await self.documents.get(organization_id=organization_id, entity_id=item_id)
        elif item_type is InboxItemType.COPILOT_INVESTIGATION:
            if "copilot.read" not in permissions and "copilot.manage" not in permissions:
                raise NotFoundError("The inbox item was not found.")
            entity = await self.investigations.get(
                organization_id=organization_id, entity_id=item_id
            )
            if entity is not None and "copilot.manage" not in permissions:
                if entity.user_id != user_id:
                    entity = None
        else:
            raise BadRequestError("Unknown inbox item type.")
        if entity is None:
            raise NotFoundError("The inbox item was not found.")
        return entity

    async def _load_context(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> _InboxContext:
        context = _InboxContext()
        context.work_items = await self.work_items.list(organization_id=organization_id, limit=1000)
        context.tasks = await self.tasks.list(organization_id=organization_id, limit=1000)
        if "industrial.read" in permissions:
            context.anomalies = await self.anomalies.list_filtered(
                organization_id=organization_id, limit=500
            )
        documents = await self.documents.list(organization_id=organization_id, limit=1000)
        context.unlinked_documents = [
            document
            for document in documents
            if document.work_item_id is None and document.task_id is None
        ]
        if "copilot.manage" in permissions:
            context.investigations = await self.investigations.list_for_organization(
                organization_id=organization_id, limit=200
            )
        elif "copilot.read" in permissions:
            context.investigations = await self.investigations.list_for_user(
                organization_id=organization_id, user_id=user_id, limit=200
            )
        approvals = await self.approvals.list_filtered(organization_id=organization_id, limit=1000)
        executions = await self.executions.list_filtered(
            organization_id=organization_id, limit=1000
        )
        employee_rows = await self.employees.list(organization_id=organization_id, limit=1000)
        context.employees = {employee.id: employee for employee in employee_rows}
        current_employee = await self.employees.get_by_user_id(
            organization_id=organization_id, user_id=user_id
        )
        context.current_employee_id = current_employee.id if current_employee else None
        context.tasks_by_id = {task.id: task for task in context.tasks}
        for approval in approvals:
            context.approvals_by_task.setdefault(approval.task_id, []).append(approval)
        for execution in executions:
            context.executions_by_task.setdefault(execution.task_id, []).append(execution)
        for document in documents:
            if document.work_item_id:
                context.documents_by_work_item.setdefault(document.work_item_id, []).append(
                    document
                )
            if document.task_id:
                context.documents_by_task.setdefault(document.task_id, []).append(document)
        machines = (
            (
                await self.session.execute(
                    select(Machine).where(Machine.organization_id == organization_id).limit(1000)
                )
            )
            .scalars()
            .all()
        )
        context.machines = {machine.id: machine for machine in machines}
        tags = (
            (
                await self.session.execute(
                    select(IndustrialTag)
                    .where(IndustrialTag.organization_id == organization_id)
                    .limit(1000)
                )
            )
            .scalars()
            .all()
        )
        context.tags = {tag.id: tag for tag in tags}
        user_ids = {
            value
            for value in [
                *(work_item.created_by_user_id for work_item in context.work_items),
                *(task.created_by_user_id for task in context.tasks),
                *(approval.requested_by_user_id for approval in approvals),
                *(approval.decided_by_user_id for approval in approvals),
                *(investigation.user_id for investigation in context.investigations),
                *(
                    document.metadata_json.get("uploaded_by_user_id")
                    for document in documents
                    if document.metadata_json
                ),
            ]
            if value
        }
        if user_ids:
            users = (
                (await self.session.execute(select(User).where(User.id.in_(user_ids))))
                .scalars()
                .all()
            )
            context.users = {user.id: user for user in users}
        return context

    def _build_items(self, context: _InboxContext) -> list[InboxItemRead]:
        items: list[InboxItemRead] = []
        for work_item in context.work_items:
            items.append(self._build_work_item(work_item, context))
        linked_task_ids = {
            work_item.task_id for work_item in context.work_items if work_item.task_id
        }
        for task in context.tasks:
            if task.id not in linked_task_ids:
                items.append(self._build_task_item(task, context))
        for anomaly in context.anomalies:
            items.append(self._build_anomaly_item(anomaly, context))
        for document in context.unlinked_documents:
            items.append(self._build_document_item(document, context))
        for investigation in context.investigations:
            items.append(self._build_investigation_item(investigation, context))
        return items

    def _build_work_item(self, work_item: WorkItem, context: _InboxContext) -> InboxItemRead:
        task = context.tasks_by_id.get(work_item.task_id) if work_item.task_id else None
        approvals = context.approvals_by_task.get(task.id, []) if task else []
        latest_approval = self._latest_approval(approvals)
        executions = context.executions_by_task.get(task.id, []) if task else []
        latest_execution = executions[0] if executions else None
        priority = task.priority if task else work_item.priority
        assigned_employee_id = task.assigned_employee_id if task else work_item.assigned_employee_id
        due_at = task.due_at if task else work_item.due_at
        ai_status = task.status.value if task else None
        terminal = work_item.status in _WORK_ITEM_TERMINAL or (
            task is not None and task.status in _TASK_TERMINAL
        )
        categories = self._categories(
            item_type=InboxItemType.WORK_ITEM,
            status=work_item.status.value,
            ai_status=ai_status,
            approval_status=latest_approval.status.value if latest_approval else None,
            priority=priority,
            assigned_employee_id=assigned_employee_id,
            due_at=due_at,
            current_employee_id=context.current_employee_id,
            source=work_item.source,
            terminal=terminal,
        )
        sender = work_item.sender_name or self._user_name(context, work_item.created_by_user_id)
        return InboxItemRead(
            id=f"{InboxItemType.WORK_ITEM.value}:{work_item.id}",
            item_type=InboxItemType.WORK_ITEM,
            item_id=work_item.id,
            categories=categories,
            primary_category=self._primary_category(categories),
            title=work_item.title,
            source=work_item.source,
            source_label=self._source_label(work_item.source),
            sender=sender,
            sender_email=work_item.sender_email,
            received_at=work_item.created_at,
            context=work_item.description or (task.description if task else None),
            priority=priority,
            assigned_employee_id=assigned_employee_id,
            assigned_employee_name=self._employee_name(
                context.employees.get(assigned_employee_id) if assigned_employee_id else None
            ),
            status=work_item.status.value,
            ai_status=ai_status,
            due_at=due_at,
            next_recommended_action=self._next_action(
                terminal=terminal,
                approval_status=latest_approval.status.value if latest_approval else None,
                ai_status=ai_status,
                status=work_item.status.value,
                due_at=due_at,
                assigned_employee_id=assigned_employee_id,
                item_type=InboxItemType.WORK_ITEM,
            ),
            original_source_reference=work_item.original_source_reference,
            work_item_id=work_item.id,
            task_id=task.id if task else work_item.task_id,
            approval_id=latest_approval.id if latest_approval else None,
            approval_status=latest_approval.status.value if latest_approval else None,
            latest_ai_execution_id=latest_execution.id if latest_execution else None,
            latest_ai_execution_status=latest_execution.status.value if latest_execution else None,
            synthetic=bool((work_item.metadata_json or {}).get("simulated"))
            or work_item.source == "demo",
            is_overdue=bool(due_at and due_at < utcnow() and not terminal),
            updated_at=max(
                work_item.updated_at, task.updated_at if task is not None else work_item.updated_at
            ),
            metadata_json=work_item.metadata_json or {},
        )

    def _build_task_item(self, task: Task, context: _InboxContext) -> InboxItemRead:
        approvals = context.approvals_by_task.get(task.id, [])
        latest_approval = self._latest_approval(approvals)
        executions = context.executions_by_task.get(task.id, [])
        latest_execution = executions[0] if executions else None
        terminal = task.status in _TASK_TERMINAL
        source = str(
            (task.metadata_json or {}).get("source")
            or ("ai_task" if task.ai_required else "internal_task")
        )
        categories = self._categories(
            item_type=InboxItemType.TASK,
            status=task.status.value,
            ai_status=task.status.value,
            approval_status=latest_approval.status.value if latest_approval else None,
            priority=task.priority,
            assigned_employee_id=task.assigned_employee_id,
            due_at=task.due_at,
            current_employee_id=context.current_employee_id,
            source=source,
            terminal=terminal,
        )
        return InboxItemRead(
            id=f"{InboxItemType.TASK.value}:{task.id}",
            item_type=InboxItemType.TASK,
            item_id=task.id,
            categories=categories,
            primary_category=self._primary_category(categories),
            title=task.title,
            source=source,
            source_label=self._source_label(source),
            sender=self._user_name(context, task.created_by_user_id),
            received_at=task.created_at,
            context=task.description,
            priority=task.priority,
            assigned_employee_id=task.assigned_employee_id,
            assigned_employee_name=self._employee_name(
                context.employees.get(task.assigned_employee_id)
                if task.assigned_employee_id
                else None
            ),
            status=task.status.value,
            ai_status=task.status.value,
            due_at=task.due_at,
            next_recommended_action=self._next_action(
                terminal=terminal,
                approval_status=latest_approval.status.value if latest_approval else None,
                ai_status=task.status.value,
                status=task.status.value,
                due_at=task.due_at,
                assigned_employee_id=task.assigned_employee_id,
                item_type=InboxItemType.TASK,
            ),
            task_id=task.id,
            approval_id=latest_approval.id if latest_approval else None,
            approval_status=latest_approval.status.value if latest_approval else None,
            latest_ai_execution_id=latest_execution.id if latest_execution else None,
            latest_ai_execution_status=latest_execution.status.value if latest_execution else None,
            synthetic=bool((task.metadata_json or {}).get("simulated")),
            is_overdue=bool(task.due_at and task.due_at < utcnow() and not terminal),
            updated_at=task.updated_at,
            metadata_json=task.metadata_json or {},
        )

    def _build_anomaly_item(self, anomaly: Anomaly, context: _InboxContext) -> InboxItemRead:
        machine = context.machines.get(anomaly.machine_id) if anomaly.machine_id else None
        tag = context.tags.get(anomaly.tag_id) if anomaly.tag_id else None
        sender = (
            machine.name
            if machine is not None
            else tag.name
            if tag is not None
            else "Industrial signal"
        )
        source = str((anomaly.metadata_json or {}).get("source") or "industrial_alert")
        terminal = anomaly.status in _ANOMALY_TERMINAL
        categories = self._categories(
            item_type=InboxItemType.ANOMALY,
            status=anomaly.status.value,
            ai_status=None,
            approval_status=None,
            priority=anomaly.priority,
            assigned_employee_id=anomaly.assigned_employee_id,
            due_at=None,
            current_employee_id=context.current_employee_id,
            source=source,
            terminal=terminal,
        )
        return InboxItemRead(
            id=f"{InboxItemType.ANOMALY.value}:{anomaly.id}",
            item_type=InboxItemType.ANOMALY,
            item_id=anomaly.id,
            categories=categories,
            primary_category=self._primary_category(categories),
            title=f"{anomaly.anomaly_type.replace('_', ' ').title()} on {sender}",
            source=source,
            source_label=self._source_label(source),
            sender=sender,
            received_at=anomaly.detected_at,
            context=anomaly.description,
            priority=anomaly.priority,
            assigned_employee_id=anomaly.assigned_employee_id,
            assigned_employee_name=self._employee_name(
                context.employees.get(anomaly.assigned_employee_id)
                if anomaly.assigned_employee_id
                else None
            ),
            status=anomaly.status.value,
            due_at=None,
            next_recommended_action=self._next_action(
                terminal=terminal,
                approval_status=None,
                ai_status=None,
                status=anomaly.status.value,
                due_at=None,
                assigned_employee_id=anomaly.assigned_employee_id,
                item_type=InboxItemType.ANOMALY,
            ),
            anomaly_id=anomaly.id,
            synthetic=bool((anomaly.metadata_json or {}).get("simulated")),
            is_overdue=False,
            updated_at=anomaly.updated_at,
            metadata_json=anomaly.metadata_json or {},
        )

    def _build_document_item(self, document: Document, context: _InboxContext) -> InboxItemRead:
        uploader_id = (document.metadata_json or {}).get("uploaded_by_user_id")
        sender = self._user_name(context, uploader_id) if uploader_id else None
        return InboxItemRead(
            id=f"{InboxItemType.DOCUMENT.value}:{document.id}",
            item_type=InboxItemType.DOCUMENT,
            item_id=document.id,
            categories=[InboxCategory.ALL],
            primary_category=InboxCategory.ALL,
            title=document.title,
            source="document",
            source_label=self._source_label("document"),
            sender=sender,
            received_at=document.created_at,
            context=f"{document.document_type} · {document.source}",
            priority=WorkItemPriority.NORMAL,
            status=document.status.value,
            next_recommended_action="Open the document or link it to a work item.",
            document_id=document.id,
            synthetic=bool((document.metadata_json or {}).get("simulated")),
            updated_at=document.updated_at,
            metadata_json=document.metadata_json or {},
        )

    def _build_investigation_item(
        self, investigation: CopilotInvestigation, context: _InboxContext
    ) -> InboxItemRead:
        ai_status = (
            "ai_completed"
            if investigation.status == "completed"
            else "ai_partially_completed"
            if investigation.status == "needs_clarification"
            else "ai_working"
            if investigation.status in {"running", "in_progress"}
            else None
        )
        categories = self._categories(
            item_type=InboxItemType.COPILOT_INVESTIGATION,
            status=investigation.status,
            ai_status=ai_status,
            approval_status=None,
            priority=WorkItemPriority.NORMAL,
            assigned_employee_id=None,
            due_at=None,
            current_employee_id=context.current_employee_id,
            source="copilot",
            terminal=False,
        )
        return InboxItemRead(
            id=f"{InboxItemType.COPILOT_INVESTIGATION.value}:{investigation.id}",
            item_type=InboxItemType.COPILOT_INVESTIGATION,
            item_id=investigation.id,
            categories=categories,
            primary_category=self._primary_category(categories),
            title=investigation.question[:255],
            source="copilot",
            source_label=self._source_label("copilot"),
            sender=self._user_name(context, investigation.user_id),
            received_at=investigation.created_at,
            context=investigation.summary or investigation.question,
            priority=WorkItemPriority.NORMAL,
            status=investigation.status,
            ai_status=ai_status,
            next_recommended_action="Review the evidence and recommended checks.",
            investigation_id=investigation.id,
            synthetic=investigation.synthetic,
            updated_at=investigation.updated_at,
            metadata_json={
                "intent": investigation.intent,
                "confidence": investigation.confidence,
                "model_provider": investigation.model_provider,
                "model_name": investigation.model_name,
            },
        )

    def _categories(
        self,
        *,
        item_type: InboxItemType,
        status: str,
        ai_status: str | None,
        approval_status: str | None,
        priority: WorkItemPriority,
        assigned_employee_id: str | None,
        due_at: datetime | None,
        current_employee_id: str | None,
        source: str,
        terminal: bool,
    ) -> list[InboxCategory]:
        categories = [InboxCategory.ALL]
        if terminal:
            categories.append(InboxCategory.COMPLETED)
        if item_type is InboxItemType.ANOMALY or source in _INDUSTRIAL_SOURCES:
            categories.append(InboxCategory.INDUSTRIAL_ALERTS)
        if (
            approval_status == ApprovalStatus.PENDING.value
            or ai_status == TaskStatus.AWAITING_APPROVAL.value
        ):
            categories.append(InboxCategory.AWAITING_APPROVAL)
        if ai_status == TaskStatus.AI_WORKING.value:
            categories.append(InboxCategory.AI_WORKING)
        if ai_status == TaskStatus.AI_PARTIALLY_COMPLETED.value:
            categories.append(InboxCategory.AI_PARTIALLY_COMPLETED)
        if ai_status == TaskStatus.AI_COMPLETED.value:
            categories.append(InboxCategory.AI_COMPLETED)
        if assigned_employee_id and assigned_employee_id == current_employee_id:
            categories.append(InboxCategory.MY_TASKS)
        elif assigned_employee_id:
            categories.append(InboxCategory.WAITING_ON_OTHERS)
        if not terminal and self._needs_attention(
            priority=priority,
            status=status,
            approval_status=approval_status,
            assigned_employee_id=assigned_employee_id,
            due_at=due_at,
            item_type=item_type,
        ):
            categories.append(InboxCategory.NEEDS_ATTENTION)
        return categories

    @staticmethod
    def _needs_attention(
        *,
        priority: WorkItemPriority,
        status: str,
        approval_status: str | None,
        assigned_employee_id: str | None,
        due_at: datetime | None,
        item_type: InboxItemType,
    ) -> bool:
        if priority in {WorkItemPriority.HIGH, WorkItemPriority.URGENT}:
            return True
        if due_at is not None and due_at < utcnow():
            return True
        if status in {"blocked", "failed", "employee_required", "needs_clarification"}:
            return True
        if approval_status == ApprovalStatus.PENDING.value:
            return True
        if item_type is InboxItemType.ANOMALY and status == AnomalyStatus.OPEN.value:
            return True
        return assigned_employee_id is None and status in {
            "new",
            "triaged",
            "assigned",
            "classified",
        }

    @staticmethod
    def _primary_category(categories: list[InboxCategory]) -> InboxCategory:
        for category in (
            InboxCategory.COMPLETED,
            InboxCategory.AWAITING_APPROVAL,
            InboxCategory.AI_WORKING,
            InboxCategory.AI_PARTIALLY_COMPLETED,
            InboxCategory.AI_COMPLETED,
            InboxCategory.INDUSTRIAL_ALERTS,
            InboxCategory.NEEDS_ATTENTION,
            InboxCategory.MY_TASKS,
            InboxCategory.WAITING_ON_OTHERS,
            InboxCategory.ALL,
        ):
            if category in categories:
                return category
        return InboxCategory.ALL

    def _next_action(
        self,
        *,
        terminal: bool,
        approval_status: str | None,
        ai_status: str | None,
        status: str,
        due_at: datetime | None,
        assigned_employee_id: str | None,
        item_type: InboxItemType,
    ) -> str:
        if terminal:
            return "Resolved. Reopen the item if more work is needed."
        if (
            approval_status == ApprovalStatus.PENDING.value
            or ai_status == TaskStatus.AWAITING_APPROVAL.value
        ):
            return "Review the approval request and record a decision."
        if ai_status == TaskStatus.AI_WORKING.value:
            return "Wait for the AI execution to finish, then review its output."
        if ai_status == TaskStatus.AI_PARTIALLY_COMPLETED.value:
            return "Review the partial AI result and complete the remaining steps."
        if ai_status == TaskStatus.AI_COMPLETED.value:
            return "Review the AI result and decide the next action."
        if ai_status == TaskStatus.EMPLOYEE_REQUIRED.value:
            return "An employee is required. Assign an owner or continue manually."
        if status == "blocked":
            return "Remove the blocker or reassign the item."
        if due_at is not None and due_at < utcnow():
            return "Escalate the overdue item and confirm a recovery plan."
        if assigned_employee_id is None:
            return "Assign an owner so the work can move forward."
        if item_type is InboxItemType.ANOMALY:
            return "Investigate the industrial alert and record the resolution."
        if item_type is InboxItemType.DOCUMENT:
            return "Open the document or link it to a work item."
        if item_type is InboxItemType.COPILOT_INVESTIGATION:
            return "Review the evidence and recommended checks."
        return "Triage the item and choose the next action."

    def _matches(
        self,
        item: InboxItemRead,
        *,
        query: str | None,
        source: str | None,
        source_group: InboxSourceGroup,
        priority: WorkItemPriority | None,
        status: str | None,
        assigned_employee_id: str | None,
        current_employee_id: str | None,
    ) -> bool:
        if source and item.source != source:
            return False
        if source_group is not InboxSourceGroup.ALL:
            if item.source not in _SOURCE_GROUPS.get(source_group, set()):
                return False
        if priority is not None and item.priority != priority:
            return False
        if status and item.status != status:
            return False
        if assigned_employee_id:
            if assigned_employee_id == "unassigned":
                if item.assigned_employee_id is not None:
                    return False
            elif assigned_employee_id == "me":
                if item.assigned_employee_id != current_employee_id:
                    return False
            elif item.assigned_employee_id != assigned_employee_id:
                return False
        if query:
            haystack = " ".join(
                value
                for value in [
                    item.title,
                    item.context,
                    item.sender,
                    item.sender_email,
                    item.source,
                    item.source_label,
                    item.assigned_employee_name,
                    item.original_source_reference,
                ]
                if value
            ).lower()
            if query.strip().lower() not in haystack:
                return False
        return True

    def _counts(self, items: list[InboxItemRead]) -> dict[str, int]:
        counts = {category.value: 0 for category in InboxCategory}
        for item in items:
            for category in item.categories:
                counts[category.value] += 1
        counts[InboxCategory.ALL.value] = len(items)
        return counts

    def _sort(
        self, items: list[InboxItemRead], *, sort: InboxSort, direction: InboxSortDirection
    ) -> list[InboxItemRead]:
        reverse = direction is InboxSortDirection.DESC
        priority_order = {
            WorkItemPriority.URGENT: 0,
            WorkItemPriority.HIGH: 1,
            WorkItemPriority.NORMAL: 2,
            WorkItemPriority.LOW: 3,
        }
        if sort is InboxSort.PRIORITY:
            return sorted(
                items,
                key=lambda item: (
                    priority_order[item.priority],
                    -item.received_at.timestamp(),
                ),
                reverse=not reverse,
            )
        if sort is InboxSort.DUE:
            if reverse:
                return sorted(
                    items,
                    key=lambda item: (
                        item.due_at is None,
                        -(item.due_at or datetime(1970, 1, 1)).timestamp(),
                        -item.received_at.timestamp(),
                    ),
                )
            return sorted(
                items,
                key=lambda item: (
                    item.due_at is None,
                    item.due_at or datetime.max,
                    -item.received_at.timestamp(),
                ),
            )
        if sort is InboxSort.UPDATED:
            return sorted(
                items, key=lambda item: (item.updated_at, item.received_at), reverse=reverse
            )
        return sorted(items, key=lambda item: item.received_at, reverse=reverse)

    @staticmethod
    def _revision(items: list[InboxItemRead]) -> str:
        if not items:
            return "empty"
        latest = max(item.updated_at for item in items)
        return f"{latest.isoformat()}:{len(items)}"

    async def _comments(
        self,
        *,
        organization_id: str,
        item: InboxItemRead,
        context: _InboxContext,
    ) -> list[InboxCommentRead]:
        comments: list[InboxCommentRead] = []
        for comment in await self.inbox_comments.list_for_item(
            organization_id=organization_id,
            item_type=item.item_type.value,
            item_id=item.item_id,
        ):
            comments.append(
                InboxCommentRead(
                    id=comment.id,
                    item_type=comment.item_type,
                    item_id=comment.item_id,
                    author_user_id=comment.author_user_id,
                    author_name=await self._resolve_user_name(
                        comment.author_user_id, context=context
                    ),
                    body=comment.body,
                    source="inbox",
                    created_at=comment.created_at,
                    metadata_json=comment.metadata_json,
                )
            )
        if item.task_id:
            for comment in await self.task_comments.list_for_task(
                organization_id=organization_id, task_id=item.task_id
            ):
                comments.append(
                    InboxCommentRead(
                        id=comment.id,
                        item_type=item.item_type.value,
                        item_id=item.item_id,
                        author_user_id=comment.author_user_id,
                        author_name=await self._resolve_user_name(
                            comment.author_user_id, context=context
                        ),
                        body=comment.body,
                        source="task",
                        created_at=comment.created_at,
                        metadata_json=comment.metadata_json,
                    )
                )
        return sorted(comments, key=lambda comment: comment.created_at)

    @staticmethod
    def _execution_read(execution: AIExecution) -> InboxAIExecutionRead:
        return InboxAIExecutionRead(
            id=execution.id,
            status=execution.status.value,
            provider=execution.provider,
            model=execution.model,
            execution_type=execution.execution_type,
            input_summary=execution.input_summary,
            output_summary=execution.output_summary,
            error_code=execution.error_code,
            error_message=execution.error_message,
            started_at=execution.started_at,
            completed_at=execution.completed_at,
            created_at=execution.created_at,
        )

    def _approval_read(self, approval: Approval, context: _InboxContext) -> InboxApprovalRead:
        return InboxApprovalRead(
            id=approval.id,
            status=approval.status.value,
            proposed_action=approval.proposed_action,
            target_type=approval.target_type,
            target_id=approval.target_id,
            change_summary=approval.change_summary,
            requested_by_user_id=approval.requested_by_user_id,
            requested_by_name=self._user_name(context, approval.requested_by_user_id),
            decided_by_user_id=approval.decided_by_user_id,
            decided_by_name=self._user_name(context, approval.decided_by_user_id),
            decision_note=approval.decision_note,
            expires_at=approval.expires_at,
            decided_at=approval.decided_at,
            executed_at=approval.executed_at,
            created_at=approval.created_at,
        )

    @staticmethod
    def _document_read(document: Document) -> InboxDocumentRead:
        return InboxDocumentRead(
            id=document.id,
            title=document.title,
            document_type=document.document_type,
            source=document.source,
            status=document.status.value,
            mime_type=document.mime_type,
            size_bytes=document.size_bytes,
            created_at=document.created_at,
        )

    @staticmethod
    def _latest_approval(approvals: list[Approval]) -> Approval | None:
        if not approvals:
            return None
        pending = [approval for approval in approvals if approval.status == ApprovalStatus.PENDING]
        return (pending or approvals)[0]

    @staticmethod
    def _source_label(source: str) -> str:
        return _SOURCE_LABELS.get(source, source.replace("_", " ").title())

    @staticmethod
    def _employee_name(employee: Employee | None) -> str | None:
        if employee is None:
            return None
        return f"{employee.first_name} {employee.last_name}".strip()

    @staticmethod
    def _user_name(context: _InboxContext, user_id: str | None) -> str | None:
        if not user_id:
            return None
        user = context.users.get(user_id)
        if user is None:
            return None
        return user.full_name or user.email

    async def _resolve_user_name(
        self, user_id: str | None, *, context: _InboxContext | None = None
    ) -> str | None:
        if not user_id:
            return None
        if context is not None:
            name = self._user_name(context, user_id)
            if name:
                return name
        user = await self.session.get(User, user_id)
        return (user.full_name or user.email) if user is not None else None

    @staticmethod
    def _parse_status(enum_type: Any, value: str) -> Any:
        try:
            return enum_type(value)
        except ValueError as exc:
            raise BadRequestError(f"Invalid status {value!r} for {enum_type.__name__}.") from exc

    @staticmethod
    def _allowed_statuses(item_type: InboxItemType) -> list[str]:
        if item_type is InboxItemType.WORK_ITEM:
            return [status.value for status in WorkItemStatus]
        if item_type is InboxItemType.TASK:
            return [status.value for status in TaskStatus]
        if item_type is InboxItemType.ANOMALY:
            return [status.value for status in AnomalyStatus]
        return []

    @staticmethod
    def _assignment_value(entity: Any, item_type: InboxItemType) -> str | None:
        if item_type in {InboxItemType.WORK_ITEM, InboxItemType.TASK, InboxItemType.ANOMALY}:
            return entity.assigned_employee_id
        return None

    @staticmethod
    def _priority_value(entity: Any, item_type: InboxItemType) -> WorkItemPriority:
        if item_type in {InboxItemType.WORK_ITEM, InboxItemType.TASK, InboxItemType.ANOMALY}:
            return entity.priority
        return WorkItemPriority.NORMAL

    @staticmethod
    def _status_value(entity: Any, item_type: InboxItemType) -> str:
        if item_type in {InboxItemType.WORK_ITEM, InboxItemType.TASK, InboxItemType.ANOMALY}:
            return entity.status.value
        return "unknown"

    @staticmethod
    def _title_value(entity: Any, item_type: InboxItemType) -> str:
        if item_type is InboxItemType.ANOMALY:
            return entity.anomaly_type.replace("_", " ").title()
        return getattr(entity, "title", "Inbox item")

    @staticmethod
    def _task_id_for_entity(entity: Any, item_type: InboxItemType) -> str | None:
        if item_type is InboxItemType.TASK:
            return entity.id
        if item_type is InboxItemType.WORK_ITEM:
            return entity.task_id
        return None

    async def _sync_task_for_work_item_status(
        self, *, organization_id: str, work_item: WorkItem, target: WorkItemStatus
    ) -> None:
        if not work_item.task_id:
            return
        task = await self.tasks.get(organization_id=organization_id, entity_id=work_item.task_id)
        if task is None:
            return
        if target in _WORK_ITEM_TERMINAL and task.status not in _TASK_TERMINAL:
            task.status = TaskStatus(target.value)
            task.completed_at = utcnow()
        elif (
            target in {WorkItemStatus.NEW, WorkItemStatus.TRIAGED} and task.status in _TASK_TERMINAL
        ):
            task.status = TaskStatus.NEW
            task.completed_at = None

    async def _sync_work_item_from_task(
        self, *, organization_id: str, task: Task, target: TaskStatus
    ) -> None:
        work_item = await self.work_items.get_by_task_id(
            organization_id=organization_id, task_id=task.id
        )
        if work_item is None:
            return
        if target in _TASK_TERMINAL:
            work_item.status = (
                WorkItemStatus.BLOCKED
                if target is TaskStatus.FAILED
                else WorkItemStatus(target.value)
            )
            work_item.resolved_at = utcnow() if target is not TaskStatus.FAILED else None
        elif target in {TaskStatus.NEW, TaskStatus.CLASSIFIED, TaskStatus.ASSIGNED}:
            work_item.status = (
                WorkItemStatus.NEW if target is TaskStatus.NEW else WorkItemStatus.TRIAGED
            )
            work_item.resolved_at = None
        elif target is TaskStatus.AWAITING_APPROVAL:
            work_item.status = WorkItemStatus.AWAITING_APPROVAL
        elif target in {
            TaskStatus.AI_WORKING,
            TaskStatus.AI_PARTIALLY_COMPLETED,
            TaskStatus.AI_COMPLETED,
            TaskStatus.EMPLOYEE_REQUIRED,
            TaskStatus.APPROVED,
            TaskStatus.EXECUTING,
        }:
            work_item.status = WorkItemStatus.IN_PROGRESS
            work_item.resolved_at = None
