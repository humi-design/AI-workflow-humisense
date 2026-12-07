"""Shared HTTP provider behaviour."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx
from jsonschema import Draft202012Validator
from pydantic import SecretStr

from app.core.errors import ConfigurationError
from app.llm.base import LLMProvider, LLMProviderError, LLMRequest, TokenUsage

logger = logging.getLogger(__name__)


class HTTPProvider(LLMProvider):
    endpoint: str
    provider_name: str

    def __init__(
        self,
        *,
        model: str,
        api_key: SecretStr | None,
        timeout_seconds: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
        input_cost_per_million: float = 0.0,
        output_cost_per_million: float = 0.0,
    ) -> None:
        self.default_model = model
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._transport = transport
        self._input_cost = input_cost_per_million
        self._output_cost = output_cost_per_million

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

    def _validate_structured(self, request: LLMRequest, content: str) -> None:
        if not request.json_schema:
            return
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise LLMProviderError(
                "The provider did not return valid JSON for the requested schema."
            ) from exc
        errors = sorted(
            Draft202012Validator(request.json_schema).iter_errors(parsed),
            key=lambda item: list(item.path),
        )
        if errors:
            raise LLMProviderError(
                "The provider response did not satisfy the requested JSON schema.",
                details={"errors": [error.message[:200] for error in errors[:5]]},
            )

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json_body: dict[str, Any] | None = None,
        data: dict[str, str] | None = None,
        retries: int = 2,
    ) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=self._timeout,
                    transport=self._transport,
                    follow_redirects=False,
                    trust_env=False,
                ) as client:
                    response = await client.request(
                        method, url, headers=headers, json=json_body, data=data
                    )
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt < retries:
                        retry_after = response.headers.get("retry-after")
                        delay = (
                            float(retry_after)
                            if retry_after and retry_after.isdigit()
                            else 0.5 * (attempt + 1)
                        )
                        await asyncio.sleep(min(delay, 5.0))
                        continue
                    raise LLMProviderError(
                        f"{self.provider_name} is temporarily unavailable "
                        f"(HTTP {response.status_code})."
                    )
                if response.status_code >= 400:
                    raise LLMProviderError(
                        f"{self.provider_name} rejected the request (HTTP {response.status_code}).",
                        details={"status": response.status_code},
                    )
                return response.json()
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
                if attempt >= retries:
                    raise LLMProviderError(f"{self.provider_name} could not be reached.") from exc
                await asyncio.sleep(0.5 * (attempt + 1))
        raise LLMProviderError(f"{self.provider_name} request failed.") from last_error


def openai_messages(request: LLMRequest) -> list[dict[str, str]]:
    return [
        {"role": message.role.value, "content": message.content} for message in request.messages
    ]
