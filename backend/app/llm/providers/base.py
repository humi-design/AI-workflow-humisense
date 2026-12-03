"""Shared behaviour for not-yet-implemented providers."""

from __future__ import annotations

from pydantic import SecretStr

from app.core.errors import ConfigurationError
from app.llm.base import LLMProvider, LLMRequest, LLMResponse


class PlaceholderProvider(LLMProvider):
    """Validates configuration and fails closed until a real client is wired."""

    def __init__(self, *, model: str, api_key: SecretStr | None) -> None:
        self.default_model = model
        self._api_key = api_key

    @property
    def configured(self) -> bool:
        return bool(self._api_key and self._api_key.get_secret_value().strip())

    async def health(self) -> bool:
        return self.configured

    async def complete(self, request: LLMRequest) -> LLMResponse:
        if not self.configured:
            raise ConfigurationError(
                f"{self.name} is not configured. Set its API key environment variable."
            )
        raise ConfigurationError(
            f"{self.name} client is not implemented yet in this release."
        )
