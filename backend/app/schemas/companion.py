"""Layer 10 AI Companion contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.models.enums import MessageRole
from app.schemas.common import APIModel

CompanionReferenceType = Literal[
    "work_item",
    "task",
    "machine",
    "production_line",
    "conversation",
    "investigation",
    "document",
    "knowledge",
]
CompanionHandoffType = Literal["task", "workforce", "investigation", "report", "approval"]


class CompanionContextRef(APIModel):
    type: CompanionReferenceType
    id: str = Field(min_length=1, max_length=255)
    label: str | None = Field(default=None, max_length=255)


class CompanionConversationCreate(APIModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    context_refs: list[CompanionContextRef] = Field(default_factory=list, max_length=10)


class CompanionConversationUpdate(APIModel):
    title: str = Field(min_length=1, max_length=255)
    context_refs: list[CompanionContextRef] | None = Field(default=None, max_length=10)


class CompanionMessageCreate(APIModel):
    content: str = Field(min_length=1, max_length=20000)
    context_refs: list[CompanionContextRef] = Field(default_factory=list, max_length=10)


class CompanionCitationRead(APIModel):
    citation_id: str
    source_type: str
    source_id: str | None = None
    title: str
    excerpt: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    synthetic: bool = False
    retrieved_at: datetime | None = None


class CompanionContextSectionRead(APIModel):
    name: str
    status: str
    count: int = 0
    detail: str | None = None


class CompanionMessageRead(APIModel):
    id: str
    organization_id: str
    conversation_id: str
    sender_user_id: str | None = None
    sequence: int
    role: MessageRole
    content: str
    token_count: int | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    citations: list[CompanionCitationRead] = Field(default_factory=list)
    context_refs: list[CompanionContextRef] = Field(default_factory=list)
    provider: str | None = None
    model: str | None = None
    used_llm: bool = False
    created_at: datetime


class CompanionConversationRead(APIModel):
    id: str
    organization_id: str
    created_by_user_id: str | None = None
    title: str
    status: str
    context_refs: list[CompanionContextRef] = Field(default_factory=list)
    retention_days: int
    message_count: int = 0
    last_message_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class CompanionConversationDetail(APIModel):
    conversation: CompanionConversationRead
    messages: list[CompanionMessageRead]
    citations: list[CompanionCitationRead] = Field(default_factory=list)
    context_sections: list[CompanionContextSectionRead] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CompanionHandoffRequest(APIModel):
    type: CompanionHandoffType
    title: str | None = Field(default=None, min_length=1, max_length=255)
    instructions: str | None = Field(default=None, max_length=10000)
    agent_key: str | None = Field(default=None, max_length=80)
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    assigned_employee_id: str | None = None


class CompanionHandoffRead(APIModel):
    type: CompanionHandoffType
    status: str
    conversation_id: str
    task_id: str | None = None
    run_id: str | None = None
    approval_id: str | None = None
    investigation_id: str | None = None
    requires_approval: bool = False
    message: str
