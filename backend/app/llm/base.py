"""LLM provider contracts.

Adding a provider means implementing :class:`LLMProvider` and registering it in
``app.llm.registry``. Callers never import a vendor SDK directly.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.errors import AppError


class ChatRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class LLMOperation(StrEnum):
    GENERAL_CONVERSATION = "general_conversation"
    INDUSTRIAL_INVESTIGATION = "industrial_investigation"
    COMPLEX_REASONING = "complex_reasoning"
    STRUCTURED_EXTRACTION = "structured_extraction"
    TASK_PLANNING = "task_planning"
    SUMMARIZATION = "summarization"
    REPORT_GENERATION = "report_generation"


class LLMErrorCategory(StrEnum):
    AUTHENTICATION = "authentication"
    RATE_LIMIT = "rate_limit"
    TIMEOUT = "timeout"
    NETWORK = "network"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    INVALID_REQUEST = "invalid_request"
    MODEL_NOT_FOUND = "model_not_found"
    STRUCTURED_OUTPUT = "structured_output"
    INVALID_RESPONSE = "invalid_response"
    QUOTA_EXCEEDED = "quota_exceeded"
    CIRCUIT_OPEN = "circuit_open"
    CANCELLED = "cancelled"
    CONFIGURATION = "configuration"
    UNKNOWN = "unknown"


class ChatMessage(BaseModel):
    role: ChatRole
    content: str


class LLMRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1)
    model: str | None = None
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1024, ge=1, le=32768)
    timeout_seconds: float | None = Field(default=None, gt=0, le=600)
    metadata: dict[str, Any] = Field(default_factory=dict)
    response_format: Literal["text", "json"] = "text"
    json_schema: dict[str, Any] | None = None
    schema_name: str = "structured_output"


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class LLMResponse(BaseModel):
    provider: str
    model: str
    content: str
    usage: TokenUsage = Field(default_factory=TokenUsage)
    cost_micros: int | None = None
    request_id: str | None = None
    finish_reason: str | None = None
    duration_ms: int = 0
    attempt_count: int = 1
    fallback_from: str | None = None
    provider_changed: bool = False


class ModelInfo(BaseModel):
    name: str
    default_model: str
    supports_streaming: bool = False
    supports_structured_output: bool = False
    timeout_seconds: float = 60.0
    max_output_tokens: int | None = None
    temperature: float | None = None


class LLMProviderError(AppError):
    status_code = 502
    code = "llm_provider_error"
    message = "The language model provider failed."

    def __init__(
        self,
        message: str | None = None,
        *,
        category: str = LLMErrorCategory.UNKNOWN.value,
        retryable: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)
        self.category = category
        self.retryable = retryable


class LLMRequestCancelled(AppError):
    status_code = 499
    code = "llm_request_cancelled"
    message = "The language model request was cancelled."


class LLMProvider(ABC):
    name: str
    default_model: str
    default_embedding_model: str = ""

    @abstractmethod
    async def complete(self, request: LLMRequest) -> LLMResponse:
        """Generate a completion for the supplied conversation."""

    @abstractmethod
    async def health(self) -> bool:
        """Return whether the provider is configured and reachable."""

    def model_info(self) -> ModelInfo:
        return ModelInfo(name=self.name, default_model=self.default_model)

    async def stream(self, request: LLMRequest) -> AsyncIterator[str]:
        """Yield text deltas. Providers without streaming fall back to one chunk."""
        response = await self.complete(request)
        yield response.content

    async def embed(self, texts: list[str], *, model: str | None = None) -> list[list[float]]:
        """Return one vector per input. Providers without embeddings fail closed."""
        raise LLMProviderError(
            f"{self.name} does not expose an embedding endpoint.",
            category=LLMErrorCategory.CONFIGURATION.value,
        )
