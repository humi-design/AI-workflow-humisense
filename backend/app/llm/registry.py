"""Provider registry: the only place vendor classes are selected."""

from __future__ import annotations

from app.core.config import LLMProviderName, Settings
from app.core.errors import ConfigurationError
from app.llm.base import LLMProvider
from app.llm.providers import AnthropicProvider, GeminiProvider, GroqProvider, OpenAIProvider

_PROVIDER_CLASSES: dict[LLMProviderName, type[LLMProvider]] = {
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "groq": GroqProvider,
    "gemini": GeminiProvider,
}


def build_provider(settings: Settings, name: LLMProviderName | None = None) -> LLMProvider:
    provider_name = name or settings.default_llm_provider
    provider_class = _PROVIDER_CLASSES.get(provider_name)
    if provider_class is None:
        raise ConfigurationError(f"Unknown LLM provider: {provider_name}")
    if provider_name == "openai":
        return OpenAIProvider(model=settings.openai_model, api_key=settings.openai_api_key)
    if provider_name == "anthropic":
        return AnthropicProvider(model=settings.anthropic_model, api_key=settings.anthropic_api_key)
    if provider_name == "gemini":
        return GeminiProvider(model=settings.gemini_model, api_key=settings.gemini_api_key)
    return GroqProvider(model=settings.groq_model, api_key=settings.groq_api_key)


def provider_status(settings: Settings) -> dict[str, bool]:
    """Report whether each provider has a key. Never returns the key itself."""
    return {
        "openai": bool(settings.openai_api_key and settings.openai_api_key.get_secret_value()),
        "anthropic": bool(
            settings.anthropic_api_key and settings.anthropic_api_key.get_secret_value()
        ),
        "groq": bool(settings.groq_api_key and settings.groq_api_key.get_secret_value()),
        "gemini": bool(settings.gemini_api_key and settings.gemini_api_key.get_secret_value()),
    }
