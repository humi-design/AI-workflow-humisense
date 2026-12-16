"""Schemas for Layer 06 AI, ML, agent, workflow, retention and alert features."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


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
    allowed_models: list[str] = Field(default_factory=list, max_length=50)
    max_output_tokens: int | None = Field(default=None, ge=1, le=32768)
    temperature: float | None = Field(default=None, ge=0, le=2)
    timeout_seconds: float | None = Field(default=None, gt=0, le=600)
    retry_policy: dict[str, int | float] = Field(default_factory=dict)


class LLMProviderUpdate(BaseModel):
    model: str | None = Field(default=None, min_length=1, max_length=160)
    api_key: str | None = Field(default=None, max_length=500)
    base_url: str | None = Field(default=None, max_length=500)
    enabled: bool | None = None
    is_default: bool | None = None
    input_cost_per_million: float | None = Field(default=None, ge=0)
    output_cost_per_million: float | None = Field(default=None, ge=0)
    monthly_token_limit: int | None = Field(default=None, ge=1)
    allowed_models: list[str] | None = Field(default=None, max_length=50)
    max_output_tokens: int | None = Field(default=None, ge=1, le=32768)
    temperature: float | None = Field(default=None, ge=0, le=2)
    timeout_seconds: float | None = Field(default=None, gt=0, le=600)
    retry_policy: dict[str, int | float] | None = None


class LLMProviderRotateKey(BaseModel):
    api_key: str = Field(min_length=1, max_length=500)


class LLMFallbackTarget(BaseModel):
    provider: Literal["openai", "anthropic", "groq", "gemini"]
    model: str | None = Field(default=None, max_length=160)


class LLMRoutingPolicyCreate(BaseModel):
    operation_type: Literal[
        "general_conversation",
        "industrial_investigation",
        "complex_reasoning",
        "structured_extraction",
        "task_planning",
        "summarization",
        "report_generation",
    ]
    provider: Literal["openai", "anthropic", "groq", "gemini"]
    model: str | None = Field(default=None, max_length=160)
    fallback_chain: list[LLMFallbackTarget] = Field(default_factory=list, max_length=10)
    allow_fallback: bool = False
    sensitive: bool = False
    enabled: bool = True
    max_output_tokens: int | None = Field(default=None, ge=1, le=32768)
    temperature: float | None = Field(default=None, ge=0, le=2)
    timeout_seconds: float | None = Field(default=None, gt=0, le=600)


class LLMRoutingPolicyUpdate(BaseModel):
    provider: Literal["openai", "anthropic", "groq", "gemini"] | None = None
    model: str | None = Field(default=None, max_length=160)
    fallback_chain: list[LLMFallbackTarget] | None = Field(default=None, max_length=10)
    allow_fallback: bool | None = None
    sensitive: bool | None = None
    enabled: bool | None = None
    max_output_tokens: int | None = Field(default=None, ge=1, le=32768)
    temperature: float | None = Field(default=None, ge=0, le=2)
    timeout_seconds: float | None = Field(default=None, gt=0, le=600)


class LLMCompleteRequest(BaseModel):
    messages: list[dict[str, str]] = Field(min_length=1, max_length=100)
    model: str | None = Field(default=None, max_length=160)
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=1024, ge=1, le=32768)
    response_format: Literal["text", "json"] = "text"
    json_schema: dict[str, Any] | None = None
    operation_type: (
        Literal[
            "general_conversation",
            "industrial_investigation",
            "complex_reasoning",
            "structured_extraction",
            "task_planning",
            "summarization",
            "report_generation",
        ]
        | None
    ) = None

    @field_validator("json_schema")
    @classmethod
    def _bounded_schema(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return value
        if len(json.dumps(value, separators=(",", ":"))) > 50_000:
            raise ValueError("json_schema must be 50,000 characters or fewer")
        stack: list[tuple[Any, int]] = [(value, 0)]
        while stack:
            item, depth = stack.pop()
            if depth > 12:
                raise ValueError("json_schema nesting is too deep")
            if isinstance(item, dict):
                stack.extend((child, depth + 1) for child in item.values())
            elif isinstance(item, list):
                stack.extend((child, depth + 1) for child in item)
        return value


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
