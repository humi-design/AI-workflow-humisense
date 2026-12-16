"""Tenant-scoped LLM gateway: providers, routing, fallback and observability."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.transport import PinnedHTTPTransport, validate_outbound_url
from app.core.config import Settings
from app.core.errors import AppError, BadRequestError, ConfigurationError, NotFoundError
from app.core.metrics import METRICS
from app.llm.base import (
    LLMErrorCategory,
    LLMOperation,
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMRequestCancelled,
    LLMResponse,
    ModelInfo,
)
from app.llm.providers import AnthropicProvider, GeminiProvider, GroqProvider, OpenAIProvider
from app.models.platform import LLMProviderConfig, LLMRoutingPolicy, LLMUsageEvent
from app.repositories.platform import (
    LLMProviderConfigRepository,
    LLMRoutingPolicyRepository,
    LLMUsageRepository,
)
from app.security.credentials import CredentialCipher

logger = logging.getLogger(__name__)


def _observe_request(
    provider: str,
    result: str,
    duration_ms: int = 0,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
) -> None:
    METRICS.increment("humisense_llm_requests_total", {"provider": provider, "result": result})
    if duration_ms:
        METRICS.observe(
            "humisense_llm_request_duration_seconds", duration_ms / 1000, {"provider": provider}
        )
    if prompt_tokens:
        METRICS.increment(
            "humisense_llm_tokens_total",
            {"provider": provider, "direction": "prompt"},
            prompt_tokens,
        )
    if completion_tokens:
        METRICS.increment(
            "humisense_llm_tokens_total",
            {"provider": provider, "direction": "completion"},
            completion_tokens,
        )


_PROVIDER_TYPES = {"openai", "anthropic", "groq", "gemini"}
_OPERATION_TYPES = {item.value for item in LLMOperation}
_SENSITIVE_OPERATIONS = {LLMOperation.INDUSTRIAL_INVESTIGATION.value}
_OPERATION_ALIASES = {
    "api_completion": LLMOperation.GENERAL_CONVERSATION.value,
    "companion_message": LLMOperation.GENERAL_CONVERSATION.value,
    "copilot_investigation": LLMOperation.INDUSTRIAL_INVESTIGATION.value,
    "agent_run": LLMOperation.TASK_PLANNING.value,
    "agent_tool": LLMOperation.GENERAL_CONVERSATION.value,
    "workforce_plan": LLMOperation.TASK_PLANNING.value,
    "workforce_summary": LLMOperation.SUMMARIZATION.value,
    "memory_summarization": LLMOperation.SUMMARIZATION.value,
    "report_generation": LLMOperation.REPORT_GENERATION.value,
    "structured_extraction": LLMOperation.STRUCTURED_EXTRACTION.value,
}


class QuotaExceededError(AppError):
    status_code = 429
    code = "llm_quota_exceeded"
    message = "The organization LLM token limit has been reached."


def _naive_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _retry_settings(record: LLMProviderConfig, settings: Settings) -> dict[str, float | int]:
    policy = record.retry_policy or {}
    return {
        "max_retries": int(policy.get("max_retries", settings.llm_max_retries)),
        "retry_base_delay_seconds": float(
            policy.get("retry_base_delay_seconds", settings.llm_retry_base_delay_seconds)
        ),
        "retry_max_delay_seconds": float(
            policy.get("retry_max_delay_seconds", settings.llm_retry_max_delay_seconds)
        ),
    }


def _provider(record: LLMProviderConfig, settings: Settings) -> LLMProvider:
    key = None
    if record.api_key_encrypted:
        try:
            key = SecretStr(
                CredentialCipher.from_settings(settings).decrypt_text(record.api_key_encrypted)
            )
        except Exception as exc:  # noqa: BLE001 - decryption is a provider boundary
            raise LLMProviderError(
                "Provider credentials could not be decrypted.",
                category=LLMErrorCategory.CONFIGURATION.value,
            ) from exc
    retry = _retry_settings(record, settings)
    kwargs: dict[str, Any] = {
        "model": record.model,
        "api_key": key,
        "timeout_seconds": record.timeout_seconds or settings.llm_timeout_seconds,
        "base_url": record.base_url,
        "max_output_tokens": record.max_output_tokens,
        "temperature": record.temperature,
        "transport": PinnedHTTPTransport(
            allow_private=settings.llm_allow_private_networks,
            require_https=not settings.llm_allow_insecure_http,
            limits=httpx.Limits(max_keepalive_connections=5, max_connections=20),
        ),
        **retry,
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


def _operation_type(operation: str, explicit: str | None) -> str:
    if explicit:
        if explicit not in _OPERATION_TYPES:
            raise BadRequestError("The selected LLM operation type is not supported.")
        return explicit
    if operation in _OPERATION_TYPES:
        return operation
    return _OPERATION_ALIASES.get(operation, LLMOperation.GENERAL_CONVERSATION.value)


class LLMProviderService:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.repo = LLMProviderConfigRepository(session)

    async def _validate_base_url(self, base_url: str | None) -> None:
        if not base_url:
            return
        await validate_outbound_url(
            base_url,
            allow_private=self.settings.llm_allow_private_networks,
            require_https=not self.settings.llm_allow_insecure_http,
        )

    def to_read(self, record: LLMProviderConfig) -> dict[str, Any]:
        return {
            "id": record.id,
            "provider": record.provider,
            "model": record.model,
            "base_url": record.base_url,
            "enabled": record.enabled,
            "is_default": record.is_default,
            "has_api_key": bool(record.api_key_encrypted),
            "allowed_models": record.allowed_models or [],
            "max_output_tokens": record.max_output_tokens,
            "temperature": record.temperature,
            "timeout_seconds": record.timeout_seconds,
            "retry_policy": record.retry_policy or {},
            "input_cost_per_million": record.input_cost_per_million,
            "output_cost_per_million": record.output_cost_per_million,
            "monthly_token_limit": record.monthly_token_limit,
            "api_key_rotated_at": record.api_key_rotated_at,
            "consecutive_failures": record.consecutive_failures,
            "circuit_open_until": record.circuit_open_until,
            "last_success_at": record.last_success_at,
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

    async def models(self, *, organization_id: str) -> list[dict[str, Any]]:
        result = []
        for record in await self.repo.list_enabled(organization_id=organization_id):
            try:
                info: ModelInfo = _provider(record, self.settings).model_info()
            except Exception:  # noqa: BLE001 - model listing must survive a bad key
                info = ModelInfo(
                    name=record.provider,
                    default_model=record.model,
                    supports_streaming=record.provider != "gemini",
                    supports_structured_output=True,
                    timeout_seconds=record.timeout_seconds or self.settings.llm_timeout_seconds,
                    max_output_tokens=record.max_output_tokens,
                    temperature=record.temperature,
                )
            result.append(
                {
                    "provider_config_id": record.id,
                    "provider": record.provider,
                    "configured_model": record.model,
                    "allowed_models": record.allowed_models or [record.model],
                    "model_info": info.model_dump(mode="json"),
                }
            )
        return result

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
        allowed_models: list[str] | None = None,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        timeout_seconds: float | None = None,
        retry_policy: dict[str, Any] | None = None,
        actor_user_id: str | None = None,
    ) -> dict[str, Any]:
        if provider not in _PROVIDER_TYPES:
            raise ConfigurationError("The selected LLM provider is not supported.")
        await self._validate_base_url(base_url)
        api_key = api_key.strip() if api_key else None
        if await self.repo.get_by_provider(organization_id=organization_id, provider=provider):
            raise AppError(
                "A provider with this name already exists for the organization.",
                status_code=409,
                code="conflict",
            )
        if is_default:
            await self.repo.clear_defaults(organization_id=organization_id)
        models = [item.strip() for item in (allowed_models or []) if item.strip()]
        if model not in models:
            models.insert(0, model)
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
                api_key_rotated_at=_naive_now() if api_key else None,
                enabled=enabled,
                is_default=is_default,
                allowed_models=models,
                max_output_tokens=max_output_tokens,
                temperature=temperature,
                timeout_seconds=timeout_seconds,
                retry_policy=retry_policy or {},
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
        api_key = api_key.strip() if isinstance(api_key, str) else None
        if "base_url" in values:
            await self._validate_base_url(values["base_url"])
        for field in (
            "model",
            "enabled",
            "is_default",
            "input_cost_per_million",
            "output_cost_per_million",
        ):
            if field in values and values[field] is None:
                values.pop(field)
        if values.get("is_default"):
            await self.repo.clear_defaults(organization_id=organization_id, except_id=provider_id)
        if api_key:
            values["api_key_encrypted"] = CredentialCipher.from_settings(
                self.settings
            ).encrypt_text(str(api_key))
            values["api_key_rotated_at"] = _naive_now()
        if values.get("provider") and values["provider"] not in _PROVIDER_TYPES:
            raise ConfigurationError("The selected LLM provider is not supported.")
        if "allowed_models" in values:
            models = [item.strip() for item in (values["allowed_models"] or []) if item.strip()]
            configured_model = values.get("model", record.model)
            if configured_model and configured_model not in models:
                models.insert(0, configured_model)
            values["allowed_models"] = models
        if "retry_policy" in values and values["retry_policy"] is None:
            values["retry_policy"] = {}
        if values.get("model") and "allowed_models" not in values:
            models = list(record.allowed_models or [])
            if models and values["model"] not in models:
                values["allowed_models"] = [*models, values["model"]]
        record = await self.repo.update(record, values)
        return self.to_read(record)

    async def rotate_key(
        self, *, organization_id: str, provider_id: str, api_key: str
    ) -> dict[str, Any]:
        if not api_key.strip():
            raise BadRequestError("An API key is required.")
        return await self.update(
            organization_id=organization_id,
            provider_id=provider_id,
            values={"api_key": api_key.strip()},
        )

    async def delete(self, *, organization_id: str, provider_id: str) -> None:
        record = await self.repo.get(organization_id=organization_id, entity_id=provider_id)
        if record is None:
            raise NotFoundError("The LLM provider was not found.")
        await self.repo.delete(record)

    async def test(self, *, organization_id: str, provider_id: str) -> dict[str, Any]:
        record = await self.repo.get(organization_id=organization_id, entity_id=provider_id)
        if record is None:
            raise NotFoundError("The LLM provider was not found.")
        try:
            healthy = await _provider(record, self.settings).health()
        except Exception:  # noqa: BLE001 - health checks report failure, never crash admin
            healthy = False
        record.last_health_status = "healthy" if healthy else "unhealthy"
        record.last_health_at = _naive_now()
        record.last_error = None if healthy else "Provider health check failed."
        await self.session.flush()
        return self.to_read(record)


class LLMRoutingPolicyService:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.policies = LLMRoutingPolicyRepository(session)
        self.providers = LLMProviderConfigRepository(session)

    def to_read(self, record: LLMRoutingPolicy) -> dict[str, Any]:
        return {
            "id": record.id,
            "operation_type": record.operation_type,
            "provider": record.provider,
            "model": record.model,
            "fallback_chain": record.fallback_chain or [],
            "allow_fallback": record.allow_fallback,
            "sensitive": record.sensitive,
            "enabled": record.enabled,
            "max_output_tokens": record.max_output_tokens,
            "temperature": record.temperature,
            "timeout_seconds": record.timeout_seconds,
            "created_by_user_id": record.created_by_user_id,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
        }

    async def _validate_target(
        self, *, organization_id: str, provider: str, model: str | None
    ) -> None:
        if provider not in _PROVIDER_TYPES:
            raise BadRequestError("The selected LLM provider is not supported.")
        record = await self.providers.get_by_provider(
            organization_id=organization_id, provider=provider
        )
        if record is None or not record.enabled:
            raise BadRequestError(f"The {provider} provider is not configured and enabled.")
        allowed = record.allowed_models or [record.model]
        if model and model not in allowed:
            raise BadRequestError(f"The model {model} is not permitted for {provider}.")

    async def _validate_chain(
        self,
        *,
        organization_id: str,
        primary_provider: str,
        chain: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        seen = {primary_provider}
        normalized: list[dict[str, Any]] = []
        for item in chain:
            provider = str(item.get("provider") or "")
            model = str(item.get("model") or "").strip() or None
            if provider in seen:
                raise BadRequestError("Fallback providers must be unique and differ from primary.")
            seen.add(provider)
            await self._validate_target(
                organization_id=organization_id, provider=provider, model=model
            )
            normalized.append({"provider": provider, "model": model})
        return normalized

    async def list(self, *, organization_id: str) -> list[dict[str, Any]]:
        return [
            self.to_read(item)
            for item in await self.policies.list(organization_id=organization_id, limit=100)
        ]

    async def create(
        self,
        *,
        organization_id: str,
        values: dict[str, Any],
        actor_user_id: str | None = None,
    ) -> dict[str, Any]:
        operation_type = str(values.get("operation_type") or "")
        if operation_type not in _OPERATION_TYPES:
            raise BadRequestError("The selected LLM operation type is not supported.")
        if await self.policies.get_by_operation(
            organization_id=organization_id, operation_type=operation_type
        ):
            raise AppError(
                "A routing policy for this operation already exists.",
                status_code=409,
                code="conflict",
            )
        provider = str(values.get("provider") or "")
        model = str(values.get("model") or "").strip() or None
        chain = values.get("fallback_chain") or []
        sensitive = bool(values.get("sensitive", False)) or operation_type in _SENSITIVE_OPERATIONS
        allow_fallback = bool(values.get("allow_fallback", False))
        if sensitive and allow_fallback:
            raise BadRequestError("Sensitive operations cannot use automatic fallback.")
        await self._validate_target(organization_id=organization_id, provider=provider, model=model)
        normalized = await self._validate_chain(
            organization_id=organization_id,
            primary_provider=provider,
            chain=chain,
        )
        record = await self.policies.add(
            LLMRoutingPolicy(
                organization_id=organization_id,
                operation_type=operation_type,
                provider=provider,
                model=model,
                fallback_chain=normalized,
                allow_fallback=allow_fallback,
                sensitive=sensitive,
                enabled=bool(values.get("enabled", True)),
                max_output_tokens=values.get("max_output_tokens"),
                temperature=values.get("temperature"),
                timeout_seconds=values.get("timeout_seconds"),
                created_by_user_id=actor_user_id,
            )
        )
        return self.to_read(record)

    async def update(
        self,
        *,
        organization_id: str,
        policy_id: str,
        values: dict[str, Any],
    ) -> dict[str, Any]:
        record = await self.policies.get(organization_id=organization_id, entity_id=policy_id)
        if record is None:
            raise NotFoundError("The LLM routing policy was not found.")
        provider = str(values.get("provider", record.provider))
        if "model" in values:
            model = str(values["model"]).strip() or None if values["model"] else None
        else:
            model = record.model
        chain = (
            values["fallback_chain"] or []
            if "fallback_chain" in values
            else record.fallback_chain or []
        )
        sensitive = (
            bool(values.get("sensitive", record.sensitive))
            or record.operation_type in _SENSITIVE_OPERATIONS
        )
        allow_fallback = bool(values.get("allow_fallback", record.allow_fallback))
        if sensitive and allow_fallback:
            raise BadRequestError("Sensitive operations cannot use automatic fallback.")
        await self._validate_target(organization_id=organization_id, provider=provider, model=model)
        normalized = await self._validate_chain(
            organization_id=organization_id,
            primary_provider=provider,
            chain=chain,
        )
        values = {
            **values,
            "provider": provider,
            "model": model,
            "fallback_chain": normalized,
            "sensitive": sensitive,
            "allow_fallback": allow_fallback,
        }
        record = await self.policies.update(record, values)
        return self.to_read(record)

    async def delete(self, *, organization_id: str, policy_id: str) -> None:
        record = await self.policies.get(organization_id=organization_id, entity_id=policy_id)
        if record is None:
            raise NotFoundError("The LLM routing policy was not found.")
        await self.policies.delete(record)


class LLMGateway:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.providers = LLMProviderConfigRepository(session)
        self.policies = LLMRoutingPolicyRepository(session)
        self.usage = LLMUsageRepository(session)

    async def _policy(
        self, *, organization_id: str, operation_type: str
    ) -> LLMRoutingPolicy | None:
        record = await self.policies.get_by_operation(
            organization_id=organization_id, operation_type=operation_type
        )
        return record if record and record.enabled else None

    async def _candidates(
        self,
        *,
        organization_id: str,
        policy: LLMRoutingPolicy | None,
        provider: str | None,
    ) -> list[dict[str, Any]]:
        enabled = await self.providers.list_enabled(organization_id=organization_id)
        by_provider = {item.provider: item for item in enabled}
        candidates: list[dict[str, Any]] = []
        if provider:
            record = by_provider.get(provider)
            if record is not None:
                candidates.append({"record": record, "model": None, "fallback": False})
            if policy and policy.allow_fallback and not policy.sensitive:
                for item in policy.fallback_chain or []:
                    target = str(item.get("provider") or "")
                    if target == provider:
                        continue
                    record = by_provider.get(target)
                    if record is not None:
                        candidates.append(
                            {"record": record, "model": item.get("model"), "fallback": True}
                        )
            return candidates
        if policy:
            record = by_provider.get(policy.provider)
            if record is not None:
                candidates.append({"record": record, "model": policy.model, "fallback": False})
            if policy.allow_fallback and not policy.sensitive:
                for item in policy.fallback_chain or []:
                    target = str(item.get("provider") or "")
                    record = by_provider.get(target)
                    if record is not None:
                        candidates.append(
                            {"record": record, "model": item.get("model"), "fallback": True}
                        )
            return candidates
        default = next(
            (item for item in enabled if item.is_default), enabled[0] if enabled else None
        )
        if default is not None:
            candidates.append({"record": default, "model": None, "fallback": False})
        return candidates

    @staticmethod
    def _model_for(
        record: LLMProviderConfig, candidate_model: str | None, request: LLMRequest
    ) -> str:
        model = candidate_model or request.model or record.model
        allowed = record.allowed_models or [record.model]
        if model not in allowed:
            raise LLMProviderError(
                f"The model {model} is not permitted for {record.provider}.",
                category=LLMErrorCategory.CONFIGURATION.value,
            )
        return model

    @staticmethod
    def _request_for(
        *,
        request: LLMRequest,
        record: LLMProviderConfig,
        policy: LLMRoutingPolicy | None,
        model: str,
        settings: Settings,
    ) -> LLMRequest:
        max_tokens = request.max_tokens
        for value in (policy.max_output_tokens if policy else None, record.max_output_tokens):
            if value:
                max_tokens = min(max_tokens, value)
        if policy and policy.temperature is not None:
            temperature = policy.temperature
        elif record.temperature is not None:
            temperature = record.temperature
        else:
            temperature = request.temperature
        timeout = (
            (policy.timeout_seconds if policy and policy.timeout_seconds is not None else None)
            or record.timeout_seconds
            or request.timeout_seconds
            or settings.llm_timeout_seconds
        )
        return request.model_copy(
            update={
                "model": model,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "timeout_seconds": timeout,
            }
        )

    @staticmethod
    def _circuit_open(record: LLMProviderConfig) -> bool:
        return bool(record.circuit_open_until and record.circuit_open_until > _naive_now())

    async def _call_provider(
        self,
        provider: LLMProvider,
        request: LLMRequest,
        *,
        cancel_event: asyncio.Event | None,
        timeout_seconds: float,
        retries: int,
    ) -> LLMResponse:
        if cancel_event is not None and cancel_event.is_set():
            raise LLMRequestCancelled()
        overall = timeout_seconds * (retries + 1) + max(0.0, timeout_seconds * 0.25)
        task = asyncio.create_task(provider.complete(request))
        waiter: asyncio.Task[bool] | None = None
        try:
            if cancel_event is not None:
                waiter = asyncio.create_task(cancel_event.wait())
                done, _ = await asyncio.wait(
                    {task, waiter}, timeout=overall, return_when=asyncio.FIRST_COMPLETED
                )
                if waiter in done and cancel_event.is_set() and not task.done():
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
                    raise LLMRequestCancelled()
                if task not in done:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
                    raise LLMProviderError(
                        "The provider request timed out.",
                        category=LLMErrorCategory.TIMEOUT.value,
                        retryable=True,
                    )
            else:
                done, _ = await asyncio.wait({task}, timeout=overall)
                if task not in done:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
                    raise LLMProviderError(
                        "The provider request timed out.",
                        category=LLMErrorCategory.TIMEOUT.value,
                        retryable=True,
                    )
            return await task
        finally:
            if waiter is not None:
                waiter.cancel()
                with suppress(asyncio.CancelledError):
                    await waiter

    async def _record(
        self,
        *,
        organization_id: str,
        record: LLMProviderConfig,
        model: str,
        operation: str,
        request_type: str,
        status: str,
        error_code: str | None = None,
        error_category: str | None = None,
        user_id: str | None = None,
        request_id: str | None = None,
        duration_ms: int = 0,
        attempt_count: int = 1,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        cost_micros: int | None = None,
        fallback_from_provider: str | None = None,
        fallback_reason: str | None = None,
        provider_changed: bool = False,
        policy: LLMRoutingPolicy | None = None,
    ) -> None:
        await self.usage.add(
            LLMUsageEvent(
                organization_id=organization_id,
                provider_config_id=record.id,
                provider=record.provider,
                model=model,
                operation=operation,
                request_type=request_type,
                user_id=user_id,
                request_id=request_id,
                duration_ms=duration_ms,
                attempt_count=attempt_count,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                cost_micros=cost_micros,
                status=status,
                error_code=error_code,
                error_category=error_category,
                fallback_from_provider=fallback_from_provider,
                fallback_reason=fallback_reason,
                provider_changed=provider_changed,
                metadata_json={
                    "policy_id": policy.id if policy else None,
                    "sensitive": policy.sensitive if policy else False,
                    "request_type": request_type,
                },
            )
        )

    async def embed(
        self,
        *,
        organization_id: str,
        texts: list[str],
        provider: str | None = None,
        model: str | None = None,
        user_id: str | None = None,
    ) -> tuple[list[list[float]], str]:
        """Embed text through a configured provider; callers may fall back locally."""
        enabled = await self.providers.list_enabled(organization_id=organization_id)
        record = (
            next((item for item in enabled if item.provider == provider), None)
            if provider
            else None
        )
        if record is None:
            record = next(
                (item for item in enabled if item.is_default), enabled[0] if enabled else None
            )
        if record is None:
            raise ConfigurationError("No enabled LLM provider is configured for this organization.")
        adapter = _provider(record, self.settings)
        selected_model = model or adapter.default_embedding_model or record.model
        started = time.perf_counter()
        try:
            vectors = await adapter.embed(texts, model=selected_model)
        except Exception as exc:
            await self._record(
                organization_id=organization_id,
                record=record,
                model=selected_model,
                operation="embedding",
                request_type="embedding",
                status="failed",
                error_code=getattr(exc, "code", type(exc).__name__),
                error_category=getattr(exc, "category", None),
                user_id=user_id,
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
            raise
        await self._record(
            organization_id=organization_id,
            record=record,
            model=selected_model,
            operation="embedding",
            request_type="embedding",
            status="succeeded",
            user_id=user_id,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
        return vectors, selected_model

    async def complete(
        self,
        *,
        organization_id: str,
        request: LLMRequest,
        provider: str | None = None,
        operation: str = "completion",
        operation_type: str | None = None,
        user_id: str | None = None,
        request_id: str | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> LLMResponse:
        request_type = _operation_type(operation, operation_type)
        policy = await self._policy(organization_id=organization_id, operation_type=request_type)
        candidates = await self._candidates(
            organization_id=organization_id, policy=policy, provider=provider
        )
        if not candidates:
            raise ConfigurationError("No enabled LLM provider is configured for this organization.")
        month_start = _naive_now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        errors: list[str] = []
        last_category = LLMErrorCategory.UNKNOWN.value
        previous_provider: str | None = None
        attempt = 0
        for candidate in candidates:
            if cancel_event is not None and cancel_event.is_set():
                raise LLMRequestCancelled()
            record: LLMProviderConfig = candidate["record"]
            fallback = bool(candidate["fallback"])
            try:
                model = self._model_for(record, candidate["model"], request)
            except LLMProviderError as exc:
                errors.append(f"{record.provider}: {exc.message}")
                last_category = exc.category
                await self._record(
                    organization_id=organization_id,
                    record=record,
                    model=candidate["model"] or record.model,
                    operation=operation,
                    request_type=request_type,
                    status="failed",
                    error_code=exc.code,
                    error_category=exc.category,
                    user_id=user_id,
                    request_id=request_id,
                    fallback_from_provider=previous_provider,
                    fallback_reason="fallback" if fallback else None,
                    provider_changed=fallback,
                    policy=policy,
                )
                _observe_request(record.provider, "failed")
                previous_provider = previous_provider or record.provider
                continue
            if record.monthly_token_limit is not None:
                used = await self.usage.tokens_since(
                    organization_id=organization_id, since=month_start, provider=record.provider
                )
                if used >= record.monthly_token_limit:
                    errors.append(f"{record.provider}: monthly token limit reached")
                    last_category = LLMErrorCategory.QUOTA_EXCEEDED.value
                    await self._record(
                        organization_id=organization_id,
                        record=record,
                        model=model,
                        operation=operation,
                        request_type=request_type,
                        status="failed",
                        error_code="llm_quota_exceeded",
                        error_category=LLMErrorCategory.QUOTA_EXCEEDED.value,
                        user_id=user_id,
                        request_id=request_id,
                        fallback_from_provider=previous_provider,
                        fallback_reason="fallback" if fallback else None,
                        provider_changed=fallback,
                        policy=policy,
                    )
                    _observe_request(record.provider, "skipped")
                    previous_provider = previous_provider or record.provider
                    continue
            if self._circuit_open(record):
                errors.append(f"{record.provider}: circuit breaker open")
                last_category = LLMErrorCategory.CIRCUIT_OPEN.value
                await self._record(
                    organization_id=organization_id,
                    record=record,
                    model=model,
                    operation=operation,
                    request_type=request_type,
                    status="failed",
                    error_code="llm_circuit_open",
                    error_category=LLMErrorCategory.CIRCUIT_OPEN.value,
                    user_id=user_id,
                    request_id=request_id,
                    fallback_from_provider=previous_provider,
                    fallback_reason="fallback" if fallback else None,
                    provider_changed=fallback,
                    policy=policy,
                )
                _observe_request(record.provider, "skipped")
                previous_provider = previous_provider or record.provider
                continue
            attempt += 1
            provider_request = self._request_for(
                request=request,
                record=record,
                policy=policy,
                model=model,
                settings=self.settings,
            )
            retry = _retry_settings(record, self.settings)
            started = time.perf_counter()
            try:
                adapter = _provider(record, self.settings)
                response = await self._call_provider(
                    adapter,
                    provider_request,
                    cancel_event=cancel_event,
                    timeout_seconds=float(
                        provider_request.timeout_seconds or self.settings.llm_timeout_seconds
                    ),
                    retries=int(retry["max_retries"]),
                )
            except LLMRequestCancelled:
                raise
            except (LLMProviderError, ConfigurationError) as exc:
                category = (
                    exc.category
                    if isinstance(exc, LLMProviderError)
                    else LLMErrorCategory.CONFIGURATION.value
                )
                last_category = category
                errors.append(f"{record.provider}: {exc.message}")
                record.consecutive_failures = (record.consecutive_failures or 0) + 1
                record.last_error = f"{category}: {exc.message}"[:1000]
                if record.consecutive_failures >= self.settings.llm_circuit_failure_threshold:
                    record.circuit_open_until = _naive_now() + timedelta(
                        seconds=self.settings.llm_circuit_cooldown_seconds
                    )
                await self.session.flush()
                await self._record(
                    organization_id=organization_id,
                    record=record,
                    model=model,
                    operation=operation,
                    request_type=request_type,
                    status="failed",
                    error_code=getattr(exc, "code", "llm_provider_error"),
                    error_category=category,
                    user_id=user_id,
                    request_id=request_id,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    attempt_count=attempt,
                    fallback_from_provider=previous_provider,
                    fallback_reason="fallback" if fallback else None,
                    provider_changed=fallback,
                    policy=policy,
                )
                _observe_request(
                    record.provider,
                    "failed",
                    duration_ms=int((time.perf_counter() - started) * 1000),
                )
                previous_provider = previous_provider or record.provider
                continue
            except Exception as exc:  # noqa: BLE001 - normalized provider boundary
                last_category = LLMErrorCategory.UNKNOWN.value
                errors.append(f"{record.provider}: provider failure")
                record.consecutive_failures = (record.consecutive_failures or 0) + 1
                record.last_error = f"unknown: {type(exc).__name__}"[:1000]
                if record.consecutive_failures >= self.settings.llm_circuit_failure_threshold:
                    record.circuit_open_until = _naive_now() + timedelta(
                        seconds=self.settings.llm_circuit_cooldown_seconds
                    )
                await self.session.flush()
                await self._record(
                    organization_id=organization_id,
                    record=record,
                    model=model,
                    operation=operation,
                    request_type=request_type,
                    status="failed",
                    error_code="llm_provider_error",
                    error_category=last_category,
                    user_id=user_id,
                    request_id=request_id,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    attempt_count=attempt,
                    fallback_from_provider=previous_provider,
                    fallback_reason="fallback" if fallback else None,
                    provider_changed=fallback,
                    policy=policy,
                )
                _observe_request(
                    record.provider,
                    "failed",
                    duration_ms=int((time.perf_counter() - started) * 1000),
                )
                previous_provider = previous_provider or record.provider
                continue
            duration_ms = int((time.perf_counter() - started) * 1000)
            record.consecutive_failures = 0
            record.circuit_open_until = None
            record.last_success_at = _naive_now()
            record.last_error = None
            await self.session.flush()
            response.duration_ms = duration_ms
            response.attempt_count = attempt
            response.fallback_from = previous_provider if fallback else None
            response.provider_changed = fallback
            await self._record(
                organization_id=organization_id,
                record=record,
                model=response.model,
                operation=operation,
                request_type=request_type,
                status="succeeded",
                user_id=user_id,
                request_id=request_id or response.request_id,
                duration_ms=duration_ms,
                attempt_count=attempt,
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
                total_tokens=response.usage.total_tokens,
                cost_micros=response.cost_micros,
                fallback_from_provider=previous_provider if fallback else None,
                fallback_reason="fallback" if fallback else None,
                provider_changed=fallback,
                policy=policy,
            )
            _observe_request(
                record.provider,
                "succeeded",
                duration_ms=duration_ms,
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
            )
            if fallback:
                logger.warning(
                    "llm_provider_fallback",
                    extra={
                        "event": "llm_provider_fallback",
                        "organization_id": organization_id,
                        "provider": record.provider,
                        "fallback_from": previous_provider,
                        "request_type": request_type,
                    },
                )
            return response
        raise LLMProviderError(
            "No configured LLM provider completed the request.",
            category=last_category,
            details={"providers": errors[:5]},
        )

    async def stream(
        self,
        *,
        organization_id: str,
        request: LLMRequest,
        provider: str | None = None,
        operation: str = "stream",
        operation_type: str | None = None,
        user_id: str | None = None,
        request_id: str | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        request_type = _operation_type(operation, operation_type)
        policy = await self._policy(organization_id=organization_id, operation_type=request_type)
        candidates = await self._candidates(
            organization_id=organization_id, policy=policy, provider=provider
        )
        if not candidates:
            raise ConfigurationError("No enabled LLM provider is configured for this organization.")
        errors: list[str] = []
        last_category = LLMErrorCategory.UNKNOWN.value
        previous_provider: str | None = None
        attempt = 0
        for candidate in candidates:
            if cancel_event is not None and cancel_event.is_set():
                raise LLMRequestCancelled()
            record: LLMProviderConfig = candidate["record"]
            fallback = bool(candidate["fallback"])
            try:
                model = self._model_for(record, candidate["model"], request)
            except LLMProviderError as exc:
                errors.append(f"{record.provider}: {exc.message}")
                last_category = exc.category
                continue
            if self._circuit_open(record):
                errors.append(f"{record.provider}: circuit breaker open")
                last_category = LLMErrorCategory.CIRCUIT_OPEN.value
                continue
            attempt += 1
            provider_request = self._request_for(
                request=request,
                record=record,
                policy=policy,
                model=model,
                settings=self.settings,
            )
            started = time.perf_counter()
            yielded = False
            try:
                adapter = _provider(record, self.settings)
                iterator = adapter.stream(provider_request)
                async for chunk in iterator:
                    if cancel_event is not None and cancel_event.is_set():
                        raise LLMRequestCancelled()
                    yielded = True
                    yield chunk
            except LLMRequestCancelled:
                raise
            except (LLMProviderError, ConfigurationError) as exc:
                category = (
                    exc.category
                    if isinstance(exc, LLMProviderError)
                    else LLMErrorCategory.CONFIGURATION.value
                )
                last_category = category
                errors.append(f"{record.provider}: {exc.message}")
                await self._record(
                    organization_id=organization_id,
                    record=record,
                    model=model,
                    operation=operation,
                    request_type=request_type,
                    status="failed",
                    error_code=getattr(exc, "code", "llm_provider_error"),
                    error_category=category,
                    user_id=user_id,
                    request_id=request_id,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    attempt_count=attempt,
                    fallback_from_provider=previous_provider,
                    fallback_reason="fallback" if fallback else None,
                    provider_changed=fallback,
                    policy=policy,
                )
                _observe_request(
                    record.provider,
                    "failed",
                    duration_ms=int((time.perf_counter() - started) * 1000),
                )
                if yielded:
                    raise
                previous_provider = previous_provider or record.provider
                continue
            await self._record(
                organization_id=organization_id,
                record=record,
                model=model,
                operation=operation,
                request_type=request_type,
                status="succeeded",
                user_id=user_id,
                request_id=request_id,
                duration_ms=int((time.perf_counter() - started) * 1000),
                attempt_count=attempt,
                fallback_from_provider=previous_provider,
                fallback_reason="fallback" if fallback else None,
                provider_changed=fallback,
                policy=policy,
            )
            _observe_request(
                record.provider,
                "succeeded",
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
            if fallback:
                logger.warning(
                    "llm_provider_fallback",
                    extra={
                        "event": "llm_provider_fallback",
                        "organization_id": organization_id,
                        "provider": record.provider,
                        "fallback_from": previous_provider,
                        "request_type": request_type,
                    },
                )
            return
        raise LLMProviderError(
            "No configured LLM provider completed the stream.",
            category=last_category,
            details={"providers": errors[:5]},
        )

    async def usage_summary(self, *, organization_id: str, days: int = 30) -> list[dict[str, Any]]:
        since = _naive_now() - timedelta(days=days)
        return await self.usage.summary(organization_id=organization_id, since=since)

    async def usage_events(
        self, *, organization_id: str, days: int = 30, limit: int = 100
    ) -> list[dict[str, Any]]:
        since = _naive_now() - timedelta(days=days)
        events = await self.usage.list_events(
            organization_id=organization_id, since=since, limit=limit
        )
        return [
            {
                "id": item.id,
                "provider": item.provider,
                "model": item.model,
                "operation": item.operation,
                "request_type": item.request_type,
                "user_id": item.user_id,
                "duration_ms": item.duration_ms,
                "attempt_count": item.attempt_count,
                "prompt_tokens": item.prompt_tokens,
                "completion_tokens": item.completion_tokens,
                "total_tokens": item.total_tokens,
                "cost_micros": item.cost_micros,
                "status": item.status,
                "error_category": item.error_category,
                "fallback_from_provider": item.fallback_from_provider,
                "provider_changed": item.provider_changed,
                "created_at": item.created_at,
            }
            for item in events
        ]
