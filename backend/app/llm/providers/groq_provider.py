"""Groq OpenAI-compatible provider."""

from __future__ import annotations

from app.llm.providers.openai_provider import OpenAIProvider


class GroqProvider(OpenAIProvider):
    name = "groq"
    provider_name = "Groq"
    endpoint = "https://api.groq.com/openai/v1/chat/completions"

    async def health(self) -> bool:
        if not self.configured:
            return False
        try:
            await self._request(
                "GET",
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {self._key()}"},
                retries=0,
            )
            return True
        except Exception:  # noqa: BLE001
            return False
