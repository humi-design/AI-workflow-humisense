"""Google Gemini Generative Language API provider."""

from __future__ import annotations

import json
from typing import Any

import httpx
from pydantic import SecretStr

from app.llm.base import ChatRole, LLMProviderError, LLMRequest, LLMResponse, TokenUsage
from app.llm.providers.base import HTTPProvider


class GeminiProvider(HTTPProvider):
    name = "gemini"
    provider_name = "Google Gemini"
    endpoint = "https://generativelanguage.googleapis.com/v1beta"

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

    def _model(self, request: LLMRequest) -> str:
        return (request.model or self.default_model).removeprefix("models/")

    async def complete(self, request: LLMRequest) -> LLMResponse:
        model = self._model(request)
        system = "\n".join(
            message.content for message in request.messages if message.role == ChatRole.SYSTEM
        )
        contents = []
        for message in request.messages:
            if message.role == ChatRole.SYSTEM:
                continue
            role = "model" if message.role == ChatRole.ASSISTANT else "user"
            contents.append({"role": role, "parts": [{"text": message.content}]})
        if not contents:
            raise LLMProviderError("Gemini requires at least one user or assistant message.")
        if request.json_schema:
            schema_text = json.dumps(request.json_schema, separators=(",", ":"))
            system = (
                f"{system}\nReturn only JSON that validates against this schema: {schema_text}"
            ).strip()
        generation: dict[str, Any] = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_tokens,
        }
        if request.json_schema or request.response_format == "json":
            generation["responseMimeType"] = "application/json"
        body: dict[str, Any] = {"contents": contents, "generationConfig": generation}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        data = await self._request(
            "POST",
            f"{self.endpoint}/models/{model}:generateContent",
            headers={"Content-Type": "application/json", "x-goog-api-key": self._key()},
            json_body=body,
        )
        try:
            content = "".join(
                part.get("text", "")
                for candidate in data.get("candidates", [])
                for part in candidate.get("content", {}).get("parts", [])
                if isinstance(part, dict)
            )
            finish_reason = data.get("candidates", [{}])[0].get("finishReason")
        except (TypeError, AttributeError) as exc:
            raise LLMProviderError("Gemini returned an unexpected response shape.") from exc
        self._validate_structured(request, content)
        usage_data = data.get("usageMetadata") or {}
        usage = TokenUsage(
            prompt_tokens=int(usage_data.get("promptTokenCount", 0)),
            completion_tokens=int(usage_data.get("candidatesTokenCount", 0)),
            total_tokens=int(usage_data.get("totalTokenCount", 0)),
        )
        return LLMResponse(
            provider=self.name,
            model=str(data.get("modelVersion") or model),
            content=content,
            usage=usage,
            cost_micros=self._cost(usage),
            request_id=data.get("responseId"),
            finish_reason=finish_reason,
        )

    async def health(self) -> bool:
        if not self.configured:
            return False
        try:
            await self._request(
                "GET",
                f"{self.endpoint}/models",
                headers={"x-goog-api-key": self._key()},
                retries=0,
            )
            return True
        except Exception:  # noqa: BLE001
            return False
