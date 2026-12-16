"""Unified Inbox API contracts."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from app.models.enums import WorkItemPriority
from app.schemas.common import APIModel


class InboxItemType(StrEnum):
    WORK_ITEM = "work_item"
    TASK = "task"
    ANOMALY = "anomaly"
    DOCUMENT = "document"
    COPILOT_INVESTIGATION = "copilot_investigation"


class InboxCategory(StrEnum):
    ALL = "all"
    NEEDS_ATTENTION = "needs_attention"
    MY_TASKS = "my_tasks"
    AI_WORKING = "ai_working"
    AI_PARTIALLY_COMPLETED = "ai_partially_completed"
    AI_COMPLETED = "ai_completed"
    AWAITING_APPROVAL = "awaiting_approval"
    WAITING_ON_OTHERS = "waiting_on_others"
    INDUSTRIAL_ALERTS = "industrial_alerts"
    COMPLETED = "completed"


class InboxSort(StrEnum):
    RECEIVED = "received"
    UPDATED = "updated"
    PRIORITY = "priority"
    DUE = "due"


class InboxSourceGroup(StrEnum):
    ALL = "all"
    EMAIL = "email"
    TEAMS = "teams"
    SLACK = "slack"
    WHATSAPP = "whatsapp"
    PRODUCTION = "production"
    AI_WORKFORCE = "ai_workforce"


class InboxSortDirection(StrEnum):
    ASC = "asc"
    DESC = "desc"


class InboxItemRead(APIModel):
    id: str
    item_type: InboxItemType
    item_id: str
    categories: list[InboxCategory]
    primary_category: InboxCategory
    title: str
    source: str
    source_label: str
    sender: str | None = None
    sender_email: str | None = None
    received_at: datetime
    context: str | None = None
    priority: WorkItemPriority
    assigned_employee_id: str | None = None
    assigned_employee_name: str | None = None
    status: str
    ai_status: str | None = None
    due_at: datetime | None = None
    next_recommended_action: str
    original_source_reference: str | None = None
    work_item_id: str | None = None
    task_id: str | None = None
    approval_id: str | None = None
    approval_status: str | None = None
    latest_ai_execution_id: str | None = None
    latest_ai_execution_status: str | None = None
    investigation_id: str | None = None
    document_id: str | None = None
    anomaly_id: str | None = None
    synthetic: bool = False
    is_overdue: bool = False
    updated_at: datetime
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class InboxPageRead(APIModel):
    items: list[InboxItemRead]
    total: int
    limit: int
    offset: int
    counts: dict[str, int]
    revision: str
    generated_at: datetime


class InboxPollRead(APIModel):
    revision: str
    counts: dict[str, int]
    source_counts: dict[str, int] = Field(default_factory=dict)
    status_counts: dict[str, int] = Field(default_factory=dict)
    current_employee_id: str | None = None
    latest_updated_at: datetime | None = None
    generated_at: datetime


class InboxCommentCreate(APIModel):
    body: str = Field(min_length=1, max_length=5000)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class InboxCommentRead(APIModel):
    id: str
    item_type: str
    item_id: str
    author_user_id: str | None = None
    author_name: str | None = None
    body: str
    source: str = "inbox"
    created_at: datetime
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class InboxAssignmentUpdate(APIModel):
    assigned_employee_id: str | None = None


class InboxPriorityUpdate(APIModel):
    priority: WorkItemPriority


class InboxStatusUpdate(APIModel):
    status: str = Field(min_length=1, max_length=40)
    note: str | None = Field(default=None, max_length=2000)


class InboxResolve(APIModel):
    note: str | None = Field(default=None, max_length=2000)


class InboxReopen(APIModel):
    note: str | None = Field(default=None, max_length=2000)


class InboxWorkItemCreate(APIModel):
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    source: str = Field(default="manual", min_length=1, max_length=80)
    source_record_id: str | None = Field(default=None, max_length=255)
    sender_name: str | None = Field(default=None, max_length=160)
    sender_email: str | None = Field(default=None, max_length=255)
    assigned_employee_id: str | None = None
    priority: WorkItemPriority = WorkItemPriority.NORMAL
    category: str | None = Field(default=None, max_length=80)
    due_at: datetime | None = None
    original_source_reference: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class InboxAIExecutionRead(APIModel):
    id: str
    status: str
    provider: str
    model: str
    execution_type: str
    input_summary: str | None = None
    output_summary: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class InboxApprovalRead(APIModel):
    id: str
    status: str
    proposed_action: str
    target_type: str
    target_id: str | None = None
    change_summary: str | None = None
    requested_by_user_id: str
    requested_by_name: str | None = None
    decided_by_user_id: str | None = None
    decided_by_name: str | None = None
    decision_note: str | None = None
    expires_at: datetime | None = None
    decided_at: datetime | None = None
    executed_at: datetime | None = None
    created_at: datetime


class InboxDocumentRead(APIModel):
    id: str
    title: str
    document_type: str
    source: str
    status: str
    mime_type: str | None = None
    size_bytes: int | None = None
    created_at: datetime


class InboxRecommendationRead(APIModel):
    id: str
    title: str
    description: str
    status: str
    priority: str
    approval_required: bool = False
    created_at: datetime


class InboxAuditRead(APIModel):
    id: str
    action: str
    actor_user_id: str | None = None
    actor_type: str
    result: str | None = None
    occurred_at: datetime
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None


class InboxItemDetailRead(APIModel):
    item: InboxItemRead
    allowed_statuses: list[str]
    comments: list[InboxCommentRead]
    ai_executions: list[InboxAIExecutionRead]
    approvals: list[InboxApprovalRead]
    documents: list[InboxDocumentRead]
    recommendations: list[InboxRecommendationRead]
    audit_events: list[InboxAuditRead]
    source_event: dict[str, Any] | None = None
    anomaly: dict[str, Any] | None = None
    investigation: dict[str, Any] | None = None
