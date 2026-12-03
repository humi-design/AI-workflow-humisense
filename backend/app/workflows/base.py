"""Workflow contracts."""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class WorkflowRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class WorkflowStep(BaseModel):
    key: str
    kind: str
    config: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)


class WorkflowDefinition(BaseModel):
    name: str
    version: int = 1
    steps: list[WorkflowStep] = Field(min_length=1)


class WorkflowRun(BaseModel):
    id: str
    workflow_name: str
    status: WorkflowRunStatus


class WorkflowEngine(ABC):
    @abstractmethod
    async def start(
        self,
        *,
        definition: WorkflowDefinition,
        organization_id: str,
        payload: dict[str, Any],
    ) -> WorkflowRun:
        """Start a workflow for one organization."""
