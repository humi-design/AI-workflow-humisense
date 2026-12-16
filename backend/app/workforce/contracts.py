"""Typed contracts for the Layer 09 AI workforce."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class WorkforceRunStatus(StrEnum):
    REQUESTED = "requested"
    PLANNED = "planned"
    AI_WORKING = "ai_working"
    PARTIALLY_COMPLETED = "partially_completed"
    AWAITING_EMPLOYEE = "awaiting_employee"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    EXECUTING = "executing"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    REJECTED = "rejected"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_RUN_STATUSES = {
    WorkforceRunStatus.COMPLETED,
    WorkforceRunStatus.REJECTED,
    WorkforceRunStatus.FAILED,
    WorkforceRunStatus.CANCELLED,
}


class TaskUnderstanding(BaseModel):
    goal: str
    desired_outcomes: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    deadline_at: datetime | None = None
    required_information: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    intent: str = "general"
    risk_level: str = "low"
    requested_actions: list[str] = Field(default_factory=list)


class PlanStep(BaseModel):
    step_key: str
    title: str
    kind: Literal["tool", "employee", "approval"] = "tool"
    tool: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)
    automated: bool = True
    requires_employee: bool = False
    requires_approval: bool = False
    risk_level: str = "low"
    assigned_employee_id: str | None = None


class TaskPlan(BaseModel):
    goal: str
    steps: list[PlanStep] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    estimated_risk: str = "low"
    automation_summary: dict[str, int] = Field(default_factory=dict)


class ToolOutcome(BaseModel):
    output: dict[str, Any] = Field(default_factory=dict)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    verification: dict[str, Any] = Field(default_factory=dict)
    external_ref: str | None = None
