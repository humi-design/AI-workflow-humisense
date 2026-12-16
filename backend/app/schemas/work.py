"""Work item, task, AI execution and approval contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field

from app.models.enums import (
    AIExecutionStatus,
    ApprovalStatus,
    TaskStatus,
    WorkItemPriority,
    WorkItemStatus,
)
from app.schemas.common import APIModel


class WorkItemCreate(APIModel):
    source: str = Field(min_length=1, max_length=80)
    source_record_id: str = Field(min_length=1, max_length=255)
    source_event_id: str | None = None
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    sender_name: str | None = Field(default=None, max_length=160)
    sender_email: str | None = Field(default=None, max_length=255)
    sender_external_id: str | None = Field(default=None, max_length=255)
    assigned_employee_id: str | None = None
    priority: WorkItemPriority = WorkItemPriority.NORMAL
    category: str | None = Field(default=None, max_length=80)
    status: WorkItemStatus = WorkItemStatus.NEW
    due_at: datetime | None = None
    task_id: str | None = None
    original_source_reference: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class WorkItemUpdate(APIModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    sender_name: str | None = Field(default=None, max_length=160)
    sender_email: str | None = Field(default=None, max_length=255)
    assigned_employee_id: str | None = None
    priority: WorkItemPriority | None = None
    category: str | None = Field(default=None, max_length=80)
    status: WorkItemStatus | None = None
    due_at: datetime | None = None
    task_id: str | None = None
    original_source_reference: str | None = None
    metadata_json: dict[str, Any] | None = None


class WorkItemRead(APIModel):
    id: str
    organization_id: str
    source: str
    source_record_id: str
    source_event_id: str | None = None
    title: str
    description: str | None = None
    sender_name: str | None = None
    sender_email: str | None = None
    sender_external_id: str | None = None
    assigned_employee_id: str | None = None
    priority: WorkItemPriority
    category: str | None = None
    status: WorkItemStatus
    due_at: datetime | None = None
    task_id: str | None = None
    original_source_reference: str | None = None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class TaskCreate(APIModel):
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    priority: WorkItemPriority = WorkItemPriority.NORMAL
    category: str | None = Field(default=None, max_length=80)
    assigned_employee_id: str | None = None
    parent_task_id: str | None = None
    work_item_id: str | None = None
    requires_approval: bool = False
    ai_required: bool = False
    due_at: datetime | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class TaskUpdate(APIModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    priority: WorkItemPriority | None = None
    category: str | None = Field(default=None, max_length=80)
    assigned_employee_id: str | None = None
    requires_approval: bool | None = None
    ai_required: bool | None = None
    due_at: datetime | None = None
    metadata_json: dict[str, Any] | None = None


class TaskStatusUpdate(APIModel):
    status: TaskStatus


class TaskCommentCreate(APIModel):
    body: str = Field(min_length=1, max_length=5000)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class TaskCommentRead(APIModel):
    id: str
    organization_id: str
    task_id: str
    author_user_id: str | None = None
    body: str
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class TaskRead(APIModel):
    id: str
    organization_id: str
    parent_task_id: str | None = None
    assigned_employee_id: str | None = None
    created_by_user_id: str | None = None
    title: str
    description: str | None = None
    status: TaskStatus
    priority: WorkItemPriority
    category: str | None = None
    requires_approval: bool
    ai_required: bool
    due_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class AIExecutionCreate(APIModel):
    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=120)
    execution_type: str = Field(default="completion", max_length=40)
    input_summary: str | None = None
    trace_id: str | None = Field(default=None, max_length=64)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class AIExecutionComplete(APIModel):
    status: AIExecutionStatus
    output_summary: str | None = None
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    cost_micros: int | None = Field(default=None, ge=0)
    error_code: str | None = Field(default=None, max_length=80)
    error_message: str | None = None
    metadata_json: dict[str, Any] | None = None


class AIExecutionRead(APIModel):
    id: str
    organization_id: str
    task_id: str
    provider: str
    model: str
    execution_type: str
    status: AIExecutionStatus
    attempt: int
    input_summary: str | None = None
    output_summary: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost_micros: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    trace_id: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    metadata_json: dict[str, Any]
    created_at: datetime


class ApprovalCreate(APIModel):
    ai_execution_id: str | None = None
    expires_at: datetime | None = None
    proposed_action: str = Field(min_length=1, max_length=160)
    target_type: str = Field(min_length=1, max_length=80)
    target_id: str | None = Field(default=None, max_length=255)
    change_summary: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    evidence_json: list[dict[str, Any]] = Field(default_factory=list, max_length=50)


class ApprovalDecision(APIModel):
    status: ApprovalStatus
    decision_note: str | None = None


class ApprovalEdit(APIModel):
    proposed_action: str | None = Field(default=None, min_length=1, max_length=160)
    target_type: str | None = Field(default=None, min_length=1, max_length=80)
    target_id: str | None = Field(default=None, max_length=255)
    change_summary: str | None = None
    payload: dict[str, Any] | None = None
    evidence_json: list[dict[str, Any]] | None = Field(default=None, max_length=50)
    edit_note: str | None = Field(default=None, max_length=2000)


class ApprovalRevision(APIModel):
    note: str = Field(min_length=1, max_length=2000)


class ApprovalReassign(APIModel):
    user_id: str
    note: str | None = Field(default=None, max_length=2000)


class ApprovalResult(APIModel):
    execution_result: dict[str, Any] = Field(default_factory=dict)
    verification_result: dict[str, Any] = Field(default_factory=dict)


class ApprovalRead(APIModel):
    id: str
    organization_id: str
    task_id: str
    ai_execution_id: str | None = None
    requested_by_user_id: str
    decided_by_user_id: str | None = None
    proposed_action: str
    target_type: str
    target_id: str | None = None
    change_summary: str | None = None
    payload: dict[str, Any]
    version: int
    parameters_hash: str | None = None
    evidence_json: list[dict[str, Any]]
    status: ApprovalStatus
    expires_at: datetime | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    revision_requested_at: datetime | None = None
    revision_note: str | None = None
    reassigned_to_user_id: str | None = None
    reassigned_at: datetime | None = None
    edited_by_user_id: str | None = None
    edited_at: datetime | None = None
    superseded_at: datetime | None = None
    executed_at: datetime | None = None
    execution_result: dict[str, Any] | None = None
    verification_result: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime
