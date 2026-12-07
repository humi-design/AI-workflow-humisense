"""Anthropic Claude Messages API provider."""

from __future__ import annotations

from typing import Any

import httpx
from pydantic import SecretStr

from app.llm.base import ChatRole, LLMProviderError, LLMRequest, LLMResponse, TokenUsage
from app.llm.providers.base import HTTPProvider


class AnthropicProvider(HTTPProvider):
    name = "anthropic"
    provider_name = "Anthropic"
    endpoint = "https://api.anthropic.com/v1/messages"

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
        super().__init__(
            model=model,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            transport=transport,
            input_cost_per_million=input_cost_per_million,
            output_cost_per_million=output_cost_per_million,
        )

    async def complete(self, request: LLMRequest) -> LLMResponse:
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
                f"{request.json_schema}"
            ).strip()
        body: dict[str, Any] = {
            "model": request.model or self.default_model,
            "messages": messages,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
        }
        if system:
            body["system"] = system
        data = await self._request(
            "POST",
            self.endpoint,
            headers={
                "x-api-key": self._key(),
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json_body=body,
        )
        try:
            content = "".join(
                block.get("text", "")
                for block in data.get("content", [])
                if block.get("type") == "text"
            )
        except (TypeError, AttributeError) as exc:
            raise LLMProviderError("Anthropic returned an unexpected response shape.") from exc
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
            model=str(data.get("model") or body["model"]),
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
                self.endpoint,
                headers={
                    "x-api-key": self._key(),
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json",
                },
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
