"""Layer 09 AI workforce contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.schemas.common import APIModel
from app.schemas.work import ApprovalRead


class WorkforceAgentCreate(APIModel):
    key: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,79}$")
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    agent_type: str = Field(default="general_assistant", max_length=80)
    responsibilities: list[str] = Field(default_factory=list, max_length=30)
    system_prompt: str = Field(min_length=1, max_length=20000)
    provider: Literal["openai", "anthropic", "groq", "gemini"] | None = None
    model: str | None = Field(default=None, max_length=160)
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    allowed_tools: list[str] = Field(default_factory=list, max_length=40)
    denied_tools: list[str] = Field(default_factory=list, max_length=40)
    permission_scope: list[str] = Field(default_factory=list, max_length=40)
    execution_limits: dict[str, Any] = Field(default_factory=dict)
    status: Literal["active", "paused", "disabled"] = "active"
    enabled: bool = True
    max_steps: int = Field(default=8, ge=1, le=30)


class WorkforceAgentUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    responsibilities: list[str] | None = Field(default=None, max_length=30)
    system_prompt: str | None = Field(default=None, min_length=1, max_length=20000)
    provider: Literal["openai", "anthropic", "groq", "gemini"] | None = None
    model: str | None = Field(default=None, max_length=160)
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None
    allowed_tools: list[str] | None = Field(default=None, max_length=40)
    denied_tools: list[str] | None = Field(default=None, max_length=40)
    permission_scope: list[str] | None = Field(default=None, max_length=40)
    execution_limits: dict[str, Any] | None = None
    status: Literal["active", "paused", "disabled"] | None = None
    enabled: bool | None = None
    max_steps: int | None = Field(default=None, ge=1, le=30)


class WorkforceRunStart(APIModel):
    agent_id: str
    input_text: str = Field(min_length=1, max_length=20000)
    context: dict[str, Any] = Field(default_factory=dict)
    task_id: str | None = None
    work_item_id: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=255)


class WorkforceResumeRequest(APIModel):
    note: str | None = Field(default=None, max_length=2000)


class WorkforceRunRead(APIModel):
    id: str
    agent_id: str
    agent_name: str | None = None
    status: str
    input_text: str
    goal: str | None = None
    output_text: str | None = None
    understanding_json: dict[str, Any]
    plan_json: dict[str, Any]
    result_json: dict[str, Any]
    verification_json: dict[str, Any]
    risk_level: str
    idempotency_key: str | None = None
    task_id: str | None = None
    escalation_task_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    trace_id: str
    requested_by_user_id: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class WorkforceRunDetail(WorkforceRunRead):
    agent: dict[str, Any]
    steps: list[dict[str, Any]]
    approvals: list[ApprovalRead]
    audit_events: list[dict[str, Any]]


class WorkforceOverview(APIModel):
    active_agents: int
    assigned_work: int
    running_executions: int
    completed_work: int
    failed_work: int
    awaiting_approval: int
    awaiting_employee: int
    recent_runs: list[dict[str, Any]]
    pending_approvals: list[ApprovalRead]
    agents: list[dict[str, Any]]
