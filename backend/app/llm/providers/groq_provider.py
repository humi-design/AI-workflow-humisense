"""Groq OpenAI-compatible provider."""

from __future__ import annotations

import httpx
from pydantic import SecretStr

from app.llm.providers.base import _join_url
from app.llm.providers.openai_provider import OpenAIProvider


class GroqProvider(OpenAIProvider):
    name = "groq"
    provider_name = "Groq"
    endpoint = "https://api.groq.com/openai/v1/chat/completions"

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

    async def health(self) -> bool:
        if not self.configured:
            return False
        try:
            await self._request(
                "GET",
                _join_url(self._base_url, "https://api.groq.com/openai/v1/models", "/models"),
                headers={"Authorization": f"Bearer {self._key()}"},
                retries=0,
            )
            return True
        except Exception:  # noqa: BLE001
            return False
