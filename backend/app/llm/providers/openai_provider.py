"""OpenAI chat-completions provider."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
from pydantic import SecretStr

from app.llm.base import LLMErrorCategory, LLMProviderError, LLMRequest, LLMResponse, TokenUsage
from app.llm.providers.base import HTTPProvider, _join_url, openai_messages


class OpenAIProvider(HTTPProvider):
    name = "openai"
    provider_name = "OpenAI"
    endpoint = "https://api.openai.com/v1/chat/completions"
    default_embedding_model = "text-embedding-3-small"
    supports_streaming = True
    supports_structured_output = True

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
        super().__init__(
            model=model,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            transport=transport,
            input_cost_per_million=input_cost_per_million,
            output_cost_per_million=output_cost_per_million,
            base_url=base_url,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
            max_retries=max_retries,
            retry_base_delay_seconds=retry_base_delay_seconds,
            retry_max_delay_seconds=retry_max_delay_seconds,
        )
        self._endpoint = _join_url(base_url, self.endpoint, "/chat/completions")

    async def complete(self, request: LLMRequest) -> LLMResponse:
        body: dict[str, Any] = {
            "model": request.model or self.default_model,
            "messages": openai_messages(request),
            "temperature": request.temperature,
            "max_tokens": self._max_tokens(request),
        }
        if request.json_schema:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": request.schema_name,
                    "schema": request.json_schema,
                    "strict": True,
                },
            }
        elif request.response_format == "json":
            body["response_format"] = {"type": "json_object"}
        data = await self._request(
            "POST",
            self._endpoint,
            headers={
                "Authorization": f"Bearer {self._key()}",
                "Content-Type": "application/json",
            },
            json_body=body,
            timeout_seconds=self._timeout_for(request),
        )
        try:
            choice = data["choices"][0]
            content = choice["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError(
                "OpenAI returned an unexpected response shape.",
                category=LLMErrorCategory.INVALID_RESPONSE.value,
            ) from exc
        self._validate_structured(request, content)
        usage_data = data.get("usage") or {}
        usage = TokenUsage(
            prompt_tokens=int(usage_data.get("prompt_tokens", 0)),
            completion_tokens=int(usage_data.get("completion_tokens", 0)),
            total_tokens=int(usage_data.get("total_tokens", 0)),
        )
        return LLMResponse(
            provider=self.name,
            model=str(data.get("model") or body["model"]),
            content=content,
            usage=usage,
            cost_micros=self._cost(usage),
            request_id=data.get("id"),
            finish_reason=choice.get("finish_reason"),
        )

    async def embed(self, texts: list[str], *, model: str | None = None) -> list[list[float]]:
        if not texts:
            return []
        data = await self._request(
            "POST",
            _join_url(self._base_url, "https://api.openai.com/v1/embeddings", "/embeddings"),
            headers={
                "Authorization": f"Bearer {self._key()}",
                "Content-Type": "application/json",
            },
            json_body={"model": model or self.default_embedding_model, "input": texts},
        )
        try:
            rows = sorted(data["data"], key=lambda item: int(item.get("index", 0)))
            return [[float(value) for value in row["embedding"]] for row in rows]
        except (KeyError, TypeError, ValueError) as exc:
            raise LLMProviderError(
                "OpenAI returned an unexpected embedding response.",
                category=LLMErrorCategory.INVALID_RESPONSE.value,
            ) from exc

    async def health(self) -> bool:
        if not self.configured:
            return False
        try:
            await self._request(
                "GET",
                _join_url(self._base_url, "https://api.openai.com/v1/models", "/models"),
                headers={"Authorization": f"Bearer {self._key()}"},
                retries=0,
            )
            return True
        except Exception:  # noqa: BLE001
            return False

    async def stream(self, request: LLMRequest) -> AsyncIterator[str]:
        body: dict[str, Any] = {
            "model": request.model or self.default_model,
            "messages": openai_messages(request),
            "temperature": request.temperature,
            "max_tokens": self._max_tokens(request),
            "stream": True,
        }
        if request.json_schema:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": request.schema_name,
                    "schema": request.json_schema,
                    "strict": True,
                },
            }
        elif request.response_format == "json":
            body["response_format"] = {"type": "json_object"}
        async with httpx.AsyncClient(
            timeout=self._timeout_for(request),
            transport=self._transport,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            async with client.stream(
                "POST",
                self._endpoint,
                headers={
                    "Authorization": f"Bearer {self._key()}",
                    "Content-Type": "application/json",
                },
                json=body,
            ) as response:
                if response.status_code >= 400:
                    raise self._status_error(response, self.provider_name)
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    payload = line[6:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        delta = json.loads(payload)["choices"][0]["delta"].get("content")
                    except (KeyError, IndexError, TypeError, json.JSONDecodeError):
                        continue
                    if delta:
                        yield delta
