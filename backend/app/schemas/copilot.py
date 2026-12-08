"""API contracts for the Industrial Copilot."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.models.enums import ConversationStatus
from app.schemas.collaboration import ConversationRead, MessageRead
from app.schemas.common import APIModel

ActionType = Literal[
    "maintenance_request",
    "inspection_request",
    "work_order",
    "shift_handover",
    "incident_report",
    "production_issue_summary",
    "quality_investigation",
    "email_draft",
    "teams_message",
    "task_assignment",
    "escalation",
]
ActionPriority = Literal["low", "normal", "high", "urgent"]


class CopilotConversationCreate(APIModel):
    title: str | None = Field(default=None, max_length=255)
    asset_id: str | None = None
    production_line_id: str | None = None


class CopilotConversationUpdate(APIModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    status: ConversationStatus | None = None


class CopilotMessageCreate(APIModel):
    content: str = Field(min_length=1, max_length=4000)
    asset_id: str | None = None
    production_line_id: str | None = None
    time_start: datetime | None = None
    time_end: datetime | None = None


class CopilotInvestigationCreate(APIModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    asset_id: str | None = None
    production_line_id: str | None = None
    time_start: datetime | None = None
    time_end: datetime | None = None


class CopilotRecommendationRead(APIModel):
    id: str
    investigation_id: str
    title: str
    description: str
    reason: str
    evidence_ids: list[str]
    priority: str
    confidence_note: str
    required_permission: str | None = None
    suggested_owner: str | None = None
    approval_required: bool
    status: str
    created_at: datetime


class CopilotInvestigationRead(APIModel):
    id: str
    organization_id: str
    user_id: str
    conversation_id: str | None = None
    asset_id: str | None = None
    production_line_id: str | None = None
    question: str
    intent: dict[str, Any]
    status: str
    time_start: datetime | None = None
    time_end: datetime | None = None
    summary: str
    observed_facts: list[dict[str, Any]]
    calculations: dict[str, Any]
    ml_findings: list[dict[str, Any]]
    hypotheses: list[dict[str, Any]]
    unknowns: list[str]
    limitations: list[str]
    recommended_checks: list[dict[str, Any]]
    recommendations: list[CopilotRecommendationRead] = Field(default_factory=list)
    evidence: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    suggested_action: dict[str, Any] | None = None
    confidence: str
    synthetic: bool
    model_provider: str | None = None
    model_name: str | None = None
    created_at: datetime


class CopilotConversationDetail(ConversationRead):
    messages: list[MessageRead] = Field(default_factory=list)
    investigations: list[CopilotInvestigationRead] = Field(default_factory=list)


class CopilotMessageResponse(APIModel):
    conversation: ConversationRead
    user_message: MessageRead
    assistant_message: MessageRead
    investigation: CopilotInvestigationRead


class CopilotActionCreate(APIModel):
    action_type: ActionType
    title: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1, max_length=8000)
    payload: dict[str, Any] = Field(default_factory=dict)
    priority: ActionPriority = "normal"
    assigned_to_user_id: str | None = None
    assigned_team: str | None = Field(default=None, max_length=160)
    conversation_id: str | None = None
    investigation_id: str | None = None


class CopilotActionUpdate(APIModel):
    action_type: ActionType | None = None
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, min_length=1, max_length=8000)
    payload: dict[str, Any] | None = None
    priority: ActionPriority | None = None
    assigned_to_user_id: str | None = None
    assigned_team: str | None = Field(default=None, max_length=160)


class CopilotActionDecision(APIModel):
    approve: bool
    note: str | None = Field(default=None, max_length=2000)


class CopilotActionRead(APIModel):
    id: str
    organization_id: str
    conversation_id: str | None = None
    investigation_id: str | None = None
    created_by_user_id: str
    action_type: str
    title: str
    description: str
    payload: dict[str, Any]
    status: str
    priority: str
    assigned_to_user_id: str | None = None
    assigned_team: str | None = None
    content_hash: str
    task_id: str | None = None
    approval_id: str | None = None
    approved_by_user_id: str | None = None
    approved_at: datetime | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
    execution_result: dict[str, Any] | None = None
    executed_at: datetime | None = None
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class CopilotKnowledgeRead(APIModel):
    id: str
    title: str
    document_type: str
    mime_type: str | None = None
    size_bytes: int | None = None
    status: str
    asset_id: str | None = None
    source_page: int | None = None
    extraction_status: str | None = None
    searchable: bool = False
    created_at: datetime
    updated_at: datetime


class CopilotContextRead(APIModel):
    assets: list[dict[str, Any]]
    production_lines: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    capabilities: dict[str, Any]
    llm_configured: bool
    synthetic_data_present: bool
