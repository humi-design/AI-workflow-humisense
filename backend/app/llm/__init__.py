"""Provider-independent LLM layer.

Only contracts and a registry exist at this stage. No provider SDK is called
and no API key is read outside ``app.core.config``.
"""

from app.llm.base import (
    ChatMessage,
    ChatRole,
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    TokenUsage,
)
from app.llm.registry import build_provider, provider_status

__all__ = [
    "ChatMessage",
    "ChatRole",
    "LLMProvider",
    "LLMProviderError",
    "LLMRequest",
    "LLMResponse",
    "TokenUsage",
    "build_provider",
    "provider_status",
]
