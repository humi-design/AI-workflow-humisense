"""Anthropic Claude Messages API provider."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
from pydantic import SecretStr

from app.llm.base import (
    ChatRole,
    LLMErrorCategory,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    TokenUsage,
)
from app.llm.providers.base import HTTPProvider, _join_url


class AnthropicProvider(HTTPProvider):
    name = "anthropic"
    provider_name = "Anthropic"
    endpoint = "https://api.anthropic.com/v1/messages"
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
        self._endpoint = _join_url(base_url, self.endpoint, "/messages")

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self._key(),
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

    def _body(self, request: LLMRequest, *, stream: bool = False) -> dict[str, Any]:
        system = "\n".join(
            message.content for message in request.messages if message.role == ChatRole.SYSTEM
        )
        messages = [
            {"role": message.role.value, "content": message.content}
            for message in request.messages
            if message.role in {ChatRole.USER, ChatRole.ASSISTANT}
        ]
        if request.json_schema:
            system = (
                f"{system}\nReturn only JSON that validates against this schema: "
                f"{json.dumps(request.json_schema)}"
            ).strip()
        body: dict[str, Any] = {
            "model": request.model or self.default_model,
            "messages": messages,
            "max_tokens": self._max_tokens(request),
            "temperature": request.temperature,
        }
        if system:
            body["system"] = system
        if stream:
            body["stream"] = True
        return body

    async def complete(self, request: LLMRequest) -> LLMResponse:
        data = await self._request(
            "POST",
            self._endpoint,
            headers=self._headers(),
            json_body=self._body(request),
            timeout_seconds=self._timeout_for(request),
        )
        try:
            content = "".join(
                block.get("text", "")
                for block in data.get("content", [])
                if block.get("type") == "text"
            )
        except (TypeError, AttributeError) as exc:
            raise LLMProviderError(
                "Anthropic returned an unexpected response shape.",
                category=LLMErrorCategory.INVALID_RESPONSE.value,
            ) from exc
        self._validate_structured(request, content)
        usage_data = data.get("usage") or {}
        usage = TokenUsage(
            prompt_tokens=int(usage_data.get("input_tokens", 0)),
            completion_tokens=int(usage_data.get("output_tokens", 0)),
            total_tokens=int(usage_data.get("input_tokens", 0))
            + int(usage_data.get("output_tokens", 0)),
        )
        return LLMResponse(
            provider=self.name,
            model=str(data.get("model") or self.default_model),
            content=content,
            usage=usage,
            cost_micros=self._cost(usage),
            request_id=data.get("id"),
            finish_reason=data.get("stop_reason"),
        )

    async def health(self) -> bool:
        if not self.configured:
            return False
        try:
            await self._request(
                "POST",
                self._endpoint,
                headers=self._headers(),
                json_body={
                    "model": self.default_model,
                    "max_tokens": 1,
                    "messages": [{"role": "user", "content": "ping"}],
                },
                retries=0,
            )
            return True
        except Exception:  # noqa: BLE001
            return False

    async def stream(self, request: LLMRequest) -> AsyncIterator[str]:
        async with httpx.AsyncClient(
            timeout=self._timeout_for(request),
            transport=self._transport,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            async with client.stream(
                "POST",
                self._endpoint,
                headers=self._headers(),
                json=self._body(request, stream=True),
            ) as response:
                if response.status_code >= 400:
                    raise self._status_error(response, self.provider_name)
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    payload = line[6:].strip()
                    try:
                        event = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    if event.get("type") == "content_block_delta":
                        text = (event.get("delta") or {}).get("text")
                        if text:
                            yield text
                    elif event.get("type") == "message_stop":
                        break
