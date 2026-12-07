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


class ChatMessage(BaseModel):
    role: ChatRole
    content: str


class LLMRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1)
    model: str | None = None
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1024, ge=1, le=32768)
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


class LLMProviderError(AppError):
    status_code = 502
    code = "llm_provider_error"
    message = "The language model provider failed."


class LLMProvider(ABC):
    name: str
    default_model: str

    @abstractmethod
    async def complete(self, request: LLMRequest) -> LLMResponse:
        """Generate a completion for the supplied conversation."""

    @abstractmethod
    async def health(self) -> bool:
        """Return whether the provider is configured and reachable."""

    async def stream(self, request: LLMRequest) -> AsyncIterator[str]:
        """Yield text deltas. Providers without streaming fall back to one chunk."""
        response = await self.complete(request)
        yield response.content
