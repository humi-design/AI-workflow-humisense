"""Anthropic Claude provider placeholder."""

from __future__ import annotations

from pydantic import SecretStr

from app.llm.providers.base import PlaceholderProvider


class AnthropicProvider(PlaceholderProvider):
    name = "anthropic"

    def __init__(self, *, model: str, api_key: SecretStr | None) -> None:
        super().__init__(model=model, api_key=api_key)
