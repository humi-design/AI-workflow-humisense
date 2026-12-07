"""Schemas for Layer 06 AI, ML, agent, workflow, retention and alert features."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class LLMProviderCreate(BaseModel):
    provider: Literal["openai", "anthropic", "groq", "gemini"]
    model: str = Field(min_length=1, max_length=160)
    api_key: str | None = Field(default=None, max_length=500)
    base_url: str | None = Field(default=None, max_length=500)
    enabled: bool = True
    is_default: bool = False
    input_cost_per_million: float = Field(default=0.0, ge=0)
    output_cost_per_million: float = Field(default=0.0, ge=0)
    monthly_token_limit: int | None = Field(default=None, ge=1)


class LLMProviderUpdate(BaseModel):
    model: str | None = Field(default=None, min_length=1, max_length=160)
    api_key: str | None = Field(default=None, max_length=500)
    base_url: str | None = Field(default=None, max_length=500)
    enabled: bool | None = None
    is_default: bool | None = None
    input_cost_per_million: float | None = Field(default=None, ge=0)
    output_cost_per_million: float | None = Field(default=None, ge=0)
    monthly_token_limit: int | None = Field(default=None, ge=1)


class LLMCompleteRequest(BaseModel):
    messages: list[dict[str, str]] = Field(min_length=1, max_length=100)
    model: str | None = Field(default=None, max_length=160)
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=1024, ge=1, le=32768)
    response_format: Literal["text", "json"] = "text"
    json_schema: dict[str, Any] | None = None


class MLTrainRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    tag_id: str
    model_type: Literal["statistical_baseline", "trend"] = "statistical_baseline"
    window_days: int = Field(default=30, ge=1, le=3650)


class MLPredictRequest(BaseModel):
    values: list[float] = Field(min_length=1, max_length=10000)
    timestamps: list[datetime] | None = None
    tag_id: str | None = None


class AgentCreate(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,79}$")
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    system_prompt: str = Field(min_length=1, max_length=20000)
    provider: Literal["openai", "anthropic", "groq", "gemini"] | None = None
    model: str | None = Field(default=None, max_length=160)
    allowed_tools: list[str] = Field(default_factory=list, max_length=30)
    denied_tools: list[str] = Field(default_factory=list, max_length=30)
    enabled: bool = True
    max_steps: int = Field(default=6, ge=1, le=20)


class AgentRunRequest(BaseModel):
    input_text: str = Field(min_length=1, max_length=20000)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    task_id: str | None = None


class WorkflowCreate(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,79}$")
    name: str = Field(min_length=1, max_length=160)
    version: int = Field(default=1, ge=1)
    definition: dict[str, Any]
    enabled: bool = True


class WorkflowRunRequest(BaseModel):
    input: dict[str, Any] = Field(default_factory=dict)


class RetentionPolicyCreate(BaseModel):
    data_class: str = Field(min_length=1, max_length=80)
    retention_days: int = Field(ge=1, le=36500)
    enabled: bool = True
    legal_hold: bool = False
    archive_before_delete: bool = False


class RetentionExecuteRequest(BaseModel):
    dry_run: bool = True
    limit: int = Field(default=1000, ge=1, le=100000)


class AlertRuleCreate(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,79}$")
    name: str = Field(min_length=1, max_length=160)
    condition_type: str = Field(min_length=1, max_length=80)
    threshold: float | None = None
    window_minutes: int = Field(default=15, ge=1, le=1440)
    severity: Literal["info", "warning", "critical"] = "warning"
    channel: Literal["email"] = "email"
    recipients: list[str] = Field(default_factory=list, max_length=20)
    enabled: bool = True
