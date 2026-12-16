"""Shared HTTP provider behaviour."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any
from urllib.parse import urlsplit

import httpx
from jsonschema import Draft202012Validator
from pydantic import SecretStr

from app.core.errors import ConfigurationError
from app.llm.base import (
    LLMErrorCategory,
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    ModelInfo,
    TokenUsage,
)

logger = logging.getLogger(__name__)


def _join_url(base_url: str | None, default: str, suffix: str) -> str:
    if not base_url:
        return default
    parsed = urlsplit(base_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ConfigurationError("The provider base URL must be an absolute HTTP(S) URL.")
    trimmed = base_url.strip().rstrip("/")
    if trimmed.endswith(suffix):
        return trimmed
    return f"{trimmed}{suffix}"


class HTTPProvider(LLMProvider):
    endpoint: str
    provider_name: str
    supports_streaming: bool = False
    supports_structured_output: bool = False

    def __init__(
        self,
        *,
        model: str,
        api_key: SecretStr | None,
        timeout_seconds: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
        input_cost_per_million: float = 0.0,
        output_cost_per_million: float = 0.0,
        base_url: str | None = None,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        max_retries: int = 2,
        retry_base_delay_seconds: float = 0.5,
        retry_max_delay_seconds: float = 5.0,
    ) -> None:
        self.default_model = model
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._transport = transport
        self._input_cost = input_cost_per_million
        self._output_cost = output_cost_per_million
        self._base_url = base_url
        self._max_output_tokens = max_output_tokens
        self._temperature = temperature
        self._max_retries = max(0, min(max_retries, 5))
        self._retry_base_delay = max(0.0, retry_base_delay_seconds)
        self._retry_max_delay = max(0.0, retry_max_delay_seconds)

    @property
    def configured(self) -> bool:
        return bool(self._api_key and self._api_key.get_secret_value().strip())

    def _key(self) -> str:
        if not self.configured:
            raise ConfigurationError(
                f"{self.provider_name} is not configured. Add an API key in provider settings."
            )
        return self._api_key.get_secret_value()  # type: ignore[union-attr]

    def _cost(self, usage: TokenUsage) -> int | None:
        if not self._input_cost and not self._output_cost:
            return None
        dollars = (
            usage.prompt_tokens * self._input_cost + usage.completion_tokens * self._output_cost
        ) / 1_000_000
        return int(round(dollars * 1_000_000))

    def model_info(self) -> ModelInfo:
        return ModelInfo(
            name=self.name,
            default_model=self.default_model,
            supports_streaming=self.supports_streaming,
            supports_structured_output=self.supports_structured_output,
            timeout_seconds=self._timeout,
            max_output_tokens=self._max_output_tokens,
            temperature=self._temperature,
        )

    def _max_tokens(self, request: LLMRequest) -> int:
        if self._max_output_tokens:
            return min(request.max_tokens, self._max_output_tokens)
        return request.max_tokens

    def _timeout_for(self, request: LLMRequest) -> float:
        return request.timeout_seconds or self._timeout

    def _validate_structured(self, request: LLMRequest, content: str) -> None:
        if not request.json_schema:
            return
        text = content.strip()
        if text.startswith("```"):
            lines = text.splitlines()[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMProviderError(
                "The provider did not return valid JSON for the requested schema.",
                category=LLMErrorCategory.STRUCTURED_OUTPUT.value,
            ) from exc
        errors = sorted(
            Draft202012Validator(request.json_schema).iter_errors(parsed),
            key=lambda item: list(item.path),
        )
        if errors:
            raise LLMProviderError(
                "The provider response did not satisfy the requested JSON schema.",
                category=LLMErrorCategory.STRUCTURED_OUTPUT.value,
                details={"errors": [error.message[:200] for error in errors[:5]]},
            )

    @staticmethod
    def _retry_after(response: httpx.Response, attempt: int) -> float:
        raw = response.headers.get("retry-after")
        if raw:
            try:
                return max(0.0, min(float(raw), 30.0))
            except ValueError:
                pass
        return 0.5 * (attempt + 1)

    @staticmethod
    def _status_error(response: httpx.Response, provider_name: str) -> LLMProviderError:
        status = response.status_code
        if status in {401, 403}:
            category = LLMErrorCategory.AUTHENTICATION
            message = f"{provider_name} rejected the API key."
            retryable = False
        elif status == 429:
            category = LLMErrorCategory.RATE_LIMIT
            message = f"{provider_name} rate limit reached."
            retryable = True
        elif status == 404:
            category = LLMErrorCategory.MODEL_NOT_FOUND
            message = f"{provider_name} model or endpoint was not found."
            retryable = False
        elif status in {400, 413, 422}:
            category = LLMErrorCategory.INVALID_REQUEST
            message = f"{provider_name} rejected the request."
            retryable = False
        elif status >= 500:
            category = LLMErrorCategory.PROVIDER_UNAVAILABLE
            message = f"{provider_name} is temporarily unavailable."
            retryable = True
        else:
            category = LLMErrorCategory.UNKNOWN
            message = f"{provider_name} returned HTTP {status}."
            retryable = False
        return LLMProviderError(
            message,
            category=category.value,
            retryable=retryable,
            details={"status": status},
        )

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json_body: dict[str, Any] | None = None,
        data: dict[str, str] | None = None,
        retries: int | None = None,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        attempts = self._max_retries if retries is None else max(0, min(retries, 5))
        timeout = timeout_seconds or self._timeout
        for attempt in range(attempts + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=timeout,
                    transport=self._transport,
                    follow_redirects=False,
                    trust_env=False,
                ) as client:
                    response = await client.request(
                        method, url, headers=headers, json=json_body, data=data
                    )
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt < attempts:
                        await asyncio.sleep(
                            min(self._retry_after(response, attempt), self._retry_max_delay)
                        )
                        continue
                    raise self._status_error(response, self.provider_name)
                if response.status_code >= 400:
                    raise self._status_error(response, self.provider_name)
                try:
                    return response.json()
                except ValueError as exc:
                    raise LLMProviderError(
                        f"{self.provider_name} returned invalid JSON.",
                        category=LLMErrorCategory.INVALID_RESPONSE.value,
                    ) from exc
            except httpx.TimeoutException as exc:
                if attempt >= attempts:
                    raise LLMProviderError(
                        f"{self.provider_name} timed out.",
                        category=LLMErrorCategory.TIMEOUT.value,
                        retryable=True,
                    ) from exc
                await asyncio.sleep(
                    min(self._retry_base_delay * (attempt + 1), self._retry_max_delay)
                )
            except httpx.NetworkError as exc:
                if attempt >= attempts:
                    raise LLMProviderError(
                        f"{self.provider_name} could not be reached.",
                        category=LLMErrorCategory.NETWORK.value,
                        retryable=True,
                    ) from exc
                await asyncio.sleep(
                    min(self._retry_base_delay * (attempt + 1), self._retry_max_delay)
                )
        raise LLMProviderError(f"{self.provider_name} request failed.")


def openai_messages(request: LLMRequest) -> list[dict[str, str]]:
    return [
        {"role": message.role.value, "content": message.content} for message in request.messages
    ]
