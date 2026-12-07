"""Provider-independent LLM layer tests."""

from __future__ import annotations

import pytest

from app.core.errors import ConfigurationError
from app.llm import ChatMessage, ChatRole, LLMRequest, build_provider, provider_status
from app.llm.providers import AnthropicProvider, GeminiProvider, GroqProvider, OpenAIProvider
from tests.conftest import build_settings


def test_default_provider_is_selected() -> None:
    provider = build_provider(build_settings())
    assert isinstance(provider, OpenAIProvider)
    assert provider.name == "openai"


@pytest.mark.parametrize(
    ("name", "expected_type"),
    [
        ("openai", OpenAIProvider),
        ("anthropic", AnthropicProvider),
        ("groq", GroqProvider),
        ("gemini", GeminiProvider),
    ],
)
def test_each_provider_can_be_built(name: str, expected_type: type) -> None:
    provider = build_provider(build_settings(), name=name)  # type: ignore[arg-type]
    assert isinstance(provider, expected_type)


async def test_provider_without_key_is_not_healthy() -> None:
    provider = build_provider(build_settings(openai_api_key=None))
    assert await provider.health() is False
    with pytest.raises(ConfigurationError):
        await provider.complete(
            LLMRequest(messages=[ChatMessage(role=ChatRole.USER, content="hello")])
        )


async def test_configured_provider_reports_health_without_exposing_the_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = build_provider(build_settings(openai_api_key="sk-test-not-real"))

    async def fake_request(*args: object, **kwargs: object) -> dict[str, object]:
        return {}

    monkeypatch.setattr(provider, "_request", fake_request)
    assert await provider.health() is True


def test_provider_status_never_returns_keys() -> None:
    status = provider_status(
        build_settings(
            openai_api_key="sk-openai",
            anthropic_api_key="sk-ant",
            groq_api_key=None,
        )
    )
    assert status == {"openai": True, "anthropic": True, "groq": False, "gemini": False}
    assert all(isinstance(value, bool) for value in status.values())


async def test_gemini_sends_key_in_header_not_query(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = build_provider(build_settings(gemini_api_key="gemini-test-key"), name="gemini")
    captured: dict[str, object] = {}

    async def fake_request(method: str, url: str, **kwargs: object) -> dict[str, object]:
        captured.update({"method": method, "url": url, "headers": kwargs.get("headers")})
        return {
            "candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}],
            "usageMetadata": {
                "promptTokenCount": 2,
                "candidatesTokenCount": 1,
                "totalTokenCount": 3,
            },
        }

    monkeypatch.setattr(provider, "_request", fake_request)
    response = await provider.complete(
        LLMRequest(messages=[ChatMessage(role=ChatRole.USER, content="hello")])
    )
    assert response.content == "ok"
    assert "key=" not in str(captured["url"])
    headers = captured["headers"]
    assert isinstance(headers, dict)
    assert headers.get("x-goog-api-key") == "gemini-test-key"
