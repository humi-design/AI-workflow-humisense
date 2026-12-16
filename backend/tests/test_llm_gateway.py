"""Layer 11 LLM gateway tests with mock providers only."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.llm.base import (
    ChatMessage,
    ChatRole,
    LLMErrorCategory,
    LLMProviderError,
    LLMRequest,
    LLMRequestCancelled,
    LLMResponse,
    TokenUsage,
)
from app.llm.providers import OpenAIProvider
from app.models.platform import LLMUsageEvent
from app.services.llm_gateway import (
    LLMGateway,
    LLMProviderService,
    LLMRoutingPolicyService,
)
from tests.conftest import build_settings
from tests.test_layer06_platform import _headers, _seed


class FakeProvider:
    def __init__(
        self,
        name: str,
        model: str,
        calls: list[str],
        *,
        fail: bool = False,
        delay: float = 0.0,
    ) -> None:
        self.name = name
        self.default_model = model
        self.calls = calls
        self.fail = fail
        self.delay = delay

    async def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(self.name)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise LLMProviderError(
                f"{self.name} failed",
                category=LLMErrorCategory.RATE_LIMIT.value,
                retryable=True,
            )
        return LLMResponse(
            provider=self.name,
            model=request.model or self.default_model,
            content="mock answer",
            usage=TokenUsage(prompt_tokens=4, completion_tokens=2, total_tokens=6),
        )

    async def health(self) -> bool:
        return not self.fail

    def model_info(self) -> object:
        return {"name": self.name, "default_model": self.default_model}


async def _configure_providers(
    session: AsyncSession, settings: Settings, organization_id: str
) -> dict[str, dict[str, object]]:
    service = LLMProviderService(session, settings=settings)
    openai = await service.create(
        organization_id=organization_id,
        provider="openai",
        model="gpt-test",
        api_key=None,
        is_default=True,
        allowed_models=["gpt-test", "gpt-reasoning"],
        retry_policy={"max_retries": 0},
    )
    groq = await service.create(
        organization_id=organization_id,
        provider="groq",
        model="llama-test",
        api_key=None,
        allowed_models=["llama-test"],
        retry_policy={"max_retries": 0},
    )
    return {"openai": openai, "groq": groq}


async def test_provider_configuration_models_and_key_rotation(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "gateway-provider-org")
    headers = await _headers(db_session, settings, user.id, org.id)
    created = client.post(
        "/api/v1/ai/providers",
        headers=headers,
        json={
            "provider": "anthropic",
            "model": "claude-test",
            "api_key": "sk-ant-not-real",
            "allowed_models": ["claude-test", "claude-reasoning"],
            "max_output_tokens": 512,
            "temperature": 0.1,
            "timeout_seconds": 20,
            "retry_policy": {"max_retries": 1, "retry_base_delay_seconds": 0},
            "monthly_token_limit": 10000,
            "input_cost_per_million": 0.5,
            "output_cost_per_million": 1.5,
        },
    )
    assert created.status_code == 201
    body = created.json()
    assert body["has_api_key"] is True
    assert body["allowed_models"] == ["claude-test", "claude-reasoning"]
    assert body["max_output_tokens"] == 512
    assert body["monthly_token_limit"] == 10000
    assert body["input_cost_per_million"] == 0.5
    assert body["output_cost_per_million"] == 1.5
    assert body["api_key_rotated_at"]
    assert "sk-ant-not-real" not in created.text

    models = client.get("/api/v1/ai/models", headers=headers)
    assert models.status_code == 200
    assert models.json()[0]["model_info"]["supports_streaming"] is True
    assert models.json()[0]["model_info"]["supports_structured_output"] is True

    updated = client.patch(
        f"/api/v1/ai/providers/{body['id']}",
        headers=headers,
        json={
            "model": "claude-next",
            "allowed_models": ["claude-next"],
            "monthly_token_limit": 5000,
            "temperature": None,
            "retry_policy": {"max_retries": 0},
        },
    )
    assert updated.status_code == 200
    updated_body = updated.json()
    assert updated_body["model"] == "claude-next"
    assert updated_body["allowed_models"] == ["claude-next"]
    assert updated_body["monthly_token_limit"] == 5000
    assert updated_body["temperature"] is None
    assert updated_body["retry_policy"] == {"max_retries": 0}

    rotated = client.post(
        f"/api/v1/ai/providers/{body['id']}/rotate-key",
        headers=headers,
        json={"api_key": "sk-ant-rotated"},
    )
    assert rotated.status_code == 200
    assert rotated.json()["has_api_key"] is True
    assert "sk-ant-rotated" not in rotated.text
    listed = client.get("/api/v1/ai/providers", headers=headers)
    assert "sk-ant" not in listed.text


async def test_routing_policy_crud_and_sensitive_validation(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "gateway-policy-org")
    headers = await _headers(db_session, settings, user.id, org.id)
    for provider, model in (("openai", "gpt-test"), ("groq", "llama-test")):
        assert (
            client.post(
                "/api/v1/ai/providers",
                headers=headers,
                json={"provider": provider, "model": model},
            ).status_code
            == 201
        )

    created = client.post(
        "/api/v1/ai/routing-policies",
        headers=headers,
        json={
            "operation_type": "general_conversation",
            "provider": "openai",
            "model": "gpt-test",
            "fallback_chain": [{"provider": "groq", "model": "llama-test"}],
            "allow_fallback": True,
            "max_output_tokens": 256,
        },
    )
    assert created.status_code == 201
    policy = created.json()
    assert policy["fallback_chain"][0]["provider"] == "groq"

    duplicate = client.post(
        "/api/v1/ai/routing-policies",
        headers=headers,
        json={"operation_type": "general_conversation", "provider": "openai"},
    )
    assert duplicate.status_code == 409

    sensitive = client.post(
        "/api/v1/ai/routing-policies",
        headers=headers,
        json={
            "operation_type": "industrial_investigation",
            "provider": "openai",
            "fallback_chain": [{"provider": "groq"}],
            "allow_fallback": True,
        },
    )
    assert sensitive.status_code == 400

    not_allowed = client.post(
        "/api/v1/ai/routing-policies",
        headers=headers,
        json={
            "operation_type": "summarization",
            "provider": "openai",
            "model": "not-permitted",
        },
    )
    assert not_allowed.status_code == 400

    updated = client.patch(
        f"/api/v1/ai/routing-policies/{policy['id']}",
        headers=headers,
        json={"fallback_chain": [], "allow_fallback": False},
    )
    assert updated.status_code == 200
    assert updated.json()["fallback_chain"] == []


async def test_gateway_falls_back_only_when_configured(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = build_settings()
    org, user = await _seed(db_session, "gateway-fallback-org")
    await _configure_providers(db_session, settings, org.id)
    await LLMRoutingPolicyService(db_session, settings=settings).create(
        organization_id=org.id,
        values={
            "operation_type": "general_conversation",
            "provider": "openai",
            "model": "gpt-test",
            "fallback_chain": [{"provider": "groq", "model": "llama-test"}],
            "allow_fallback": True,
        },
        actor_user_id=user.id,
    )
    calls: list[str] = []
    adapters = {
        "openai": FakeProvider("openai", "gpt-test", calls, fail=True),
        "groq": FakeProvider("groq", "llama-test", calls),
    }
    monkeypatch.setattr(
        "app.services.llm_gateway._provider", lambda record, _: adapters[record.provider]
    )
    response = await LLMGateway(db_session, settings=settings).complete(
        organization_id=org.id,
        request=LLMRequest(messages=[ChatMessage(role=ChatRole.USER, content="hello")]),
        operation="api_completion",
        user_id=user.id,
    )
    assert calls == ["openai", "groq"]
    assert response.provider == "groq"
    assert response.provider_changed is True
    assert response.fallback_from == "openai"
    events = list((await db_session.execute(select(LLMUsageEvent))).scalars().all())
    by_status = {item.status: item for item in events}
    assert by_status["failed"].error_category == LLMErrorCategory.RATE_LIMIT.value
    assert by_status["succeeded"].fallback_from_provider == "openai"
    assert by_status["succeeded"].provider_changed is True
    assert by_status["succeeded"].user_id == user.id
    assert by_status["succeeded"].request_type == "general_conversation"


async def test_no_policy_does_not_silently_switch_providers(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = build_settings()
    org, _ = await _seed(db_session, "gateway-no-policy-org")
    await _configure_providers(db_session, settings, org.id)
    calls: list[str] = []
    adapters = {
        "openai": FakeProvider("openai", "gpt-test", calls, fail=True),
        "groq": FakeProvider("groq", "llama-test", calls),
    }
    monkeypatch.setattr(
        "app.services.llm_gateway._provider", lambda record, _: adapters[record.provider]
    )
    with pytest.raises(LLMProviderError):
        await LLMGateway(db_session, settings=settings).complete(
            organization_id=org.id,
            request=LLMRequest(messages=[ChatMessage(role=ChatRole.USER, content="hello")]),
            operation="api_completion",
        )
    assert calls == ["openai"]


async def test_sensitive_policy_never_falls_back(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = build_settings()
    org, user = await _seed(db_session, "gateway-sensitive-org")
    await _configure_providers(db_session, settings, org.id)
    await LLMRoutingPolicyService(db_session, settings=settings).create(
        organization_id=org.id,
        values={
            "operation_type": "industrial_investigation",
            "provider": "openai",
            "fallback_chain": [{"provider": "groq"}],
            "allow_fallback": False,
            "sensitive": True,
        },
        actor_user_id=user.id,
    )
    calls: list[str] = []
    adapters = {
        "openai": FakeProvider("openai", "gpt-test", calls, fail=True),
        "groq": FakeProvider("groq", "llama-test", calls),
    }
    monkeypatch.setattr(
        "app.services.llm_gateway._provider", lambda record, _: adapters[record.provider]
    )
    with pytest.raises(LLMProviderError):
        await LLMGateway(db_session, settings=settings).complete(
            organization_id=org.id,
            request=LLMRequest(messages=[ChatMessage(role=ChatRole.USER, content="hello")]),
            operation="copilot_investigation",
            user_id=user.id,
        )
    assert calls == ["openai"]


async def test_cancellation_and_timeout_are_normalized(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = build_settings()
    org, _ = await _seed(db_session, "gateway-reliability-org")
    configs = await _configure_providers(db_session, settings, org.id)
    calls: list[str] = []
    adapters = {
        "openai": FakeProvider("openai", "gpt-test", calls, delay=0.2),
        "groq": FakeProvider("groq", "llama-test", calls, delay=0.2),
    }
    monkeypatch.setattr(
        "app.services.llm_gateway._provider", lambda record, _: adapters[record.provider]
    )
    gateway = LLMGateway(db_session, settings=settings)
    cancel = asyncio.Event()
    cancel.set()
    with pytest.raises(LLMRequestCancelled):
        await gateway.complete(
            organization_id=org.id,
            request=LLMRequest(messages=[ChatMessage(role=ChatRole.USER, content="hello")]),
            operation="api_completion",
            cancel_event=cancel,
        )
    assert calls == []

    await LLMProviderService(db_session, settings=settings).update(
        organization_id=org.id,
        provider_id=str(configs["groq"]["id"]),
        values={"timeout_seconds": 0.01, "retry_policy": {"max_retries": 0}},
    )
    with pytest.raises(LLMProviderError) as exc_info:
        await LLMGateway(db_session, settings=settings).complete(
            organization_id=org.id,
            request=LLMRequest(messages=[ChatMessage(role=ChatRole.USER, content="hello")]),
            provider="groq",
            operation="api_completion",
        )
    assert exc_info.value.category == LLMErrorCategory.TIMEOUT.value


async def test_circuit_breaker_skips_after_failure_threshold(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = build_settings(llm_circuit_failure_threshold=1)
    org, _ = await _seed(db_session, "gateway-circuit-org")
    await _configure_providers(db_session, settings, org.id)
    calls: list[str] = []
    adapters = {
        "openai": FakeProvider("openai", "gpt-test", calls, fail=True),
        "groq": FakeProvider("groq", "llama-test", calls),
    }
    monkeypatch.setattr(
        "app.services.llm_gateway._provider", lambda record, _: adapters[record.provider]
    )
    gateway = LLMGateway(db_session, settings=settings)
    for _ in range(2):
        with pytest.raises(LLMProviderError):
            await gateway.complete(
                organization_id=org.id,
                request=LLMRequest(messages=[ChatMessage(role=ChatRole.USER, content="hello")]),
                operation="api_completion",
            )
    assert calls == ["openai"]


async def test_provider_rate_limit_retry_and_structured_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"retry-after": "0"})
        return httpx.Response(
            200,
            json={
                "id": "resp-1",
                "model": "gpt-test",
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3},
            },
        )

    provider = OpenAIProvider(
        model="gpt-test",
        api_key=SecretStr("sk-test"),
        transport=httpx.MockTransport(handler),
        max_retries=1,
        retry_base_delay_seconds=0,
        retry_max_delay_seconds=0,
    )
    response = await provider.complete(
        LLMRequest(messages=[ChatMessage(role=ChatRole.USER, content="hello")])
    )
    assert response.content == "ok"
    assert attempts == 2

    async def invalid_request(*args: object, **kwargs: object) -> dict[str, object]:
        return {"choices": [{"message": {"content": "not json"}}], "usage": {}}

    monkeypatch.setattr(provider, "_request", invalid_request)
    with pytest.raises(LLMProviderError) as exc_info:
        await provider.complete(
            LLMRequest(
                messages=[ChatMessage(role=ChatRole.USER, content="hello")],
                json_schema={"type": "object", "required": ["answer"]},
            )
        )
    assert exc_info.value.category == LLMErrorCategory.STRUCTURED_OUTPUT.value
