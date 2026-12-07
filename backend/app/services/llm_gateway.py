"""Tenant-scoped LLM provider configuration, routing, fallback and usage."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ConfigurationError, NotFoundError
from app.llm.base import LLMProvider, LLMProviderError, LLMRequest, LLMResponse
from app.llm.providers import AnthropicProvider, GeminiProvider, GroqProvider, OpenAIProvider
from app.models.platform import LLMProviderConfig, LLMUsageEvent
from app.repositories.platform import LLMProviderConfigRepository, LLMUsageRepository
from app.security.credentials import CredentialCipher

logger = logging.getLogger(__name__)

_PROVIDER_TYPES = {"openai", "anthropic", "groq", "gemini"}


class QuotaExceededError(AppError):
    status_code = 429
    code = "llm_quota_exceeded"
    message = "The organization LLM token limit has been reached."


def _provider(record: LLMProviderConfig, settings: Settings) -> LLMProvider:
    key = None
    if record.api_key_encrypted:
        key = SecretStr(
            CredentialCipher.from_settings(settings).decrypt_text(record.api_key_encrypted)
        )
    kwargs = {
        "model": record.model,
        "api_key": key,
        "timeout_seconds": settings.llm_timeout_seconds,
        "input_cost_per_million": record.input_cost_per_million,
        "output_cost_per_million": record.output_cost_per_million,
    }
    if record.provider == "openai":
        return OpenAIProvider(**kwargs)
    if record.provider == "anthropic":
        return AnthropicProvider(**kwargs)
    if record.provider == "groq":
        return GroqProvider(**kwargs)
    if record.provider == "gemini":
        return GeminiProvider(**kwargs)
    raise ConfigurationError("The selected LLM provider is not supported.")


class LLMProviderService:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.repo = LLMProviderConfigRepository(session)

    def to_read(self, record: LLMProviderConfig) -> dict[str, Any]:
        return {
            "id": record.id,
            "provider": record.provider,
            "model": record.model,
            "base_url": record.base_url,
            "enabled": record.enabled,
            "is_default": record.is_default,
            "has_api_key": bool(record.api_key_encrypted),
            "input_cost_per_million": record.input_cost_per_million,
            "output_cost_per_million": record.output_cost_per_million,
            "monthly_token_limit": record.monthly_token_limit,
            "last_health_status": record.last_health_status,
            "last_health_at": record.last_health_at,
            "last_error": record.last_error,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
        }

    async def list(self, *, organization_id: str) -> list[dict[str, Any]]:
        return [
            self.to_read(item)
            for item in await self.repo.list(organization_id=organization_id, limit=100)
        ]

    async def create(
        self,
        *,
        organization_id: str,
        provider: str,
        model: str,
        api_key: str | None,
        base_url: str | None = None,
        enabled: bool = True,
        is_default: bool = False,
        input_cost_per_million: float = 0.0,
        output_cost_per_million: float = 0.0,
        monthly_token_limit: int | None = None,
        actor_user_id: str | None = None,
    ) -> dict[str, Any]:
        if provider not in _PROVIDER_TYPES:
            raise ConfigurationError("The selected LLM provider is not supported.")
        if await self.repo.get_by_provider(organization_id=organization_id, provider=provider):
            raise AppError(
                "A provider with this name already exists for the organization.",
                status_code=409,
                code="conflict",
            )
        if is_default:
            await self.repo.clear_defaults(organization_id=organization_id)
        record = await self.repo.add(
            LLMProviderConfig(
                organization_id=organization_id,
                provider=provider,
                model=model,
                base_url=base_url,
                api_key_encrypted=(
                    CredentialCipher.from_settings(self.settings).encrypt_text(api_key)
                    if api_key
                    else None
                ),
                enabled=enabled,
                is_default=is_default,
                input_cost_per_million=input_cost_per_million,
                output_cost_per_million=output_cost_per_million,
                monthly_token_limit=monthly_token_limit,
            )
        )
        return self.to_read(record)

    async def update(
        self,
        *,
        organization_id: str,
        provider_id: str,
        values: dict[str, Any],
        actor_user_id: str | None = None,
    ) -> dict[str, Any]:
        record = await self.repo.get(organization_id=organization_id, entity_id=provider_id)
        if record is None:
            raise NotFoundError("The LLM provider was not found.")
        api_key = values.pop("api_key", None)
        if values.get("is_default"):
            await self.repo.clear_defaults(organization_id=organization_id, except_id=provider_id)
        if api_key:
            values["api_key_encrypted"] = CredentialCipher.from_settings(
                self.settings
            ).encrypt_text(str(api_key))
        if values.get("provider") and values["provider"] not in _PROVIDER_TYPES:
            raise ConfigurationError("The selected LLM provider is not supported.")
        record = await self.repo.update(record, values)
        return self.to_read(record)

    async def delete(self, *, organization_id: str, provider_id: str) -> None:
        record = await self.repo.get(organization_id=organization_id, entity_id=provider_id)
        if record is None:
            raise NotFoundError("The LLM provider was not found.")
        await self.repo.delete(record)

    async def test(self, *, organization_id: str, provider_id: str) -> dict[str, Any]:
        record = await self.repo.get(organization_id=organization_id, entity_id=provider_id)
        if record is None:
            raise NotFoundError("The LLM provider was not found.")
        healthy = await _provider(record, self.settings).health()
        record.last_health_status = "healthy" if healthy else "unhealthy"
        record.last_health_at = datetime.now(UTC).replace(tzinfo=None)
        record.last_error = None if healthy else "Provider health check failed."
        await self.session.flush()
        return self.to_read(record)


class LLMGateway:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.providers = LLMProviderConfigRepository(session)
        self.usage = LLMUsageRepository(session)

    async def _provider_records(
        self, *, organization_id: str, provider: str | None
    ) -> list[LLMProviderConfig]:
        enabled = await self.providers.list_enabled(organization_id=organization_id)
        if provider:
            return [item for item in enabled if item.provider == provider]
        return sorted(enabled, key=lambda item: (not item.is_default, item.created_at))

    async def complete(
        self,
        *,
        organization_id: str,
        request: LLMRequest,
        provider: str | None = None,
        operation: str = "completion",
        request_id: str | None = None,
    ) -> LLMResponse:
        records = await self._provider_records(organization_id=organization_id, provider=provider)
        if not records:
            raise ConfigurationError("No enabled LLM provider is configured for this organization.")
        month_start = datetime.now(UTC).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0, tzinfo=None
        )
        errors: list[str] = []
        for record in records:
            if record.monthly_token_limit is not None:
                used = await self.usage.tokens_since(
                    organization_id=organization_id, since=month_start, provider=record.provider
                )
                if used >= record.monthly_token_limit:
                    errors.append(f"{record.provider}: monthly token limit reached")
                    continue
            try:
                response = await _provider(record, self.settings).complete(request)
            except LLMProviderError as exc:
                errors.append(f"{record.provider}: {exc.message}")
                await self.usage.add(
                    LLMUsageEvent(
                        organization_id=organization_id,
                        provider_config_id=record.id,
                        provider=record.provider,
                        model=record.model,
                        operation=operation,
                        status="failed",
                        error_code=exc.code,
                        request_id=request_id,
                    )
                )
                continue
            await self.usage.add(
                LLMUsageEvent(
                    organization_id=organization_id,
                    provider_config_id=record.id,
                    provider=response.provider,
                    model=response.model,
                    operation=operation,
                    prompt_tokens=response.usage.prompt_tokens,
                    completion_tokens=response.usage.completion_tokens,
                    total_tokens=response.usage.total_tokens,
                    cost_micros=response.cost_micros,
                    status="succeeded",
                    request_id=request_id,
                )
            )
            return response
        raise LLMProviderError(
            "No configured LLM provider completed the request.",
            details={"providers": errors[:5]},
        )

    async def usage_summary(self, *, organization_id: str, days: int = 30) -> list[dict[str, Any]]:
        since = datetime.now(UTC) - timedelta(days=days)
        return await self.usage.summary(
            organization_id=organization_id, since=since.replace(tzinfo=None)
        )
