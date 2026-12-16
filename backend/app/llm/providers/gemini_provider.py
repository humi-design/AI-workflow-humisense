"""Google Gemini Generative Language API provider."""

from __future__ import annotations

import json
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


class GeminiProvider(HTTPProvider):
    name = "gemini"
    provider_name = "Google Gemini"
    endpoint = "https://generativelanguage.googleapis.com/v1beta"
    default_embedding_model = "text-embedding-004"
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
        self._api_base = (base_url or self.endpoint).rstrip("/")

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
            "maxOutputTokens": self._max_tokens(request),
        }
        if request.json_schema or request.response_format == "json":
            generation["responseMimeType"] = "application/json"
        body: dict[str, Any] = {"contents": contents, "generationConfig": generation}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        data = await self._request(
            "POST",
            f"{self._api_base}/models/{model}:generateContent",
            headers={"Content-Type": "application/json", "x-goog-api-key": self._key()},
            json_body=body,
            timeout_seconds=self._timeout_for(request),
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
            raise LLMProviderError(
                "Gemini returned an unexpected response shape.",
                category=LLMErrorCategory.INVALID_RESPONSE.value,
            ) from exc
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

    async def embed(self, texts: list[str], *, model: str | None = None) -> list[list[float]]:
        if not texts:
            return []
        selected = (model or self.default_embedding_model).removeprefix("models/")
        vectors: list[list[float]] = []
        for text in texts:
            data = await self._request(
                "POST",
                f"{self._api_base}/models/{selected}:embedContent",
                headers={"Content-Type": "application/json", "x-goog-api-key": self._key()},
                json_body={"content": {"parts": [{"text": text}]}},
            )
            try:
                vectors.append([float(value) for value in data["embedding"]["values"]])
            except (KeyError, TypeError, ValueError) as exc:
                raise LLMProviderError(
                    "Gemini returned an unexpected embedding response.",
                    category=LLMErrorCategory.INVALID_RESPONSE.value,
                ) from exc
        return vectors

    async def health(self) -> bool:
        if not self.configured:
            return False
        try:
            await self._request(
                "GET",
                _join_url(self._base_url, f"{self.endpoint}/models", "/models"),
                headers={"x-goog-api-key": self._key()},
                retries=0,
            )
            return True
        except Exception:  # noqa: BLE001
            return False
