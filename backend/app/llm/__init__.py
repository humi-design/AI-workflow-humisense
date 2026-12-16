"""Provider-independent LLM layer.

Only contracts and a registry exist at this stage. No provider SDK is called
and no API key is read outside ``app.core.config``.
"""

from app.llm.base import (
    ChatMessage,
    ChatRole,
    LLMErrorCategory,
    LLMOperation,
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMRequestCancelled,
    LLMResponse,
    ModelInfo,
    TokenUsage,
)
from app.llm.registry import build_provider, provider_status

__all__ = [
    "ChatMessage",
    "ChatRole",
    "LLMErrorCategory",
    "LLMOperation",
    "LLMProvider",
    "LLMProviderError",
    "LLMRequest",
    "LLMRequestCancelled",
    "LLMResponse",
    "ModelInfo",
    "TokenUsage",
    "build_provider",
    "provider_status",
]
