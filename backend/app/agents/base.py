"""Agent contracts."""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class AgentRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class AgentSpec(BaseModel):
    name: str
    description: str = ""
    system_prompt: str
    model: str | None = None
    tools: list[str] = Field(default_factory=list)


class AgentRun(BaseModel):
    id: str
    agent_name: str
    status: AgentRunStatus
    output: str | None = None


class AgentRuntime(ABC):
    @abstractmethod
    async def run(
        self,
        *,
        spec: AgentSpec,
        organization_id: str,
        input_text: str,
        context: dict[str, Any] | None = None,
    ) -> AgentRun:
        """Execute one agent run inside a single organization."""
