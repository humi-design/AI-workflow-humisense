"""Domain-separated encryption for sensitive values stored at rest."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings
from app.core.errors import ConfigurationError


class SensitiveDataCipher:
    def __init__(self, key: bytes) -> None:
        self._fernet = Fernet(key)

    @classmethod
    def from_settings(cls, settings: Settings, *, domain: str) -> SensitiveDataCipher:
        source = settings.secret_key.get_secret_value()
        digest = hashlib.sha256(
            f"humisense:{domain}:v1:".encode() + source.encode("utf-8")
        ).digest()
        return cls(base64.urlsafe_b64encode(digest))

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError) as exc:
            raise ConfigurationError("Sensitive data could not be decrypted.") from exc
