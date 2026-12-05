"""Encryption for connector credentials at rest.

The key is derived from ``CONNECTOR_ENCRYPTION_KEY`` when configured, otherwise
from ``SECRET_KEY`` with a domain separator. Credentials are only decrypted in
the connector runtime and are never returned by API schemas.
"""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings
from app.core.errors import ConfigurationError


class CredentialCipher:
    def __init__(self, key: bytes) -> None:
        self._fernet = Fernet(key)

    @classmethod
    def from_settings(cls, settings: Settings) -> CredentialCipher:
        configured = settings.connector_encryption_key
        source = (
            configured.get_secret_value()
            if configured is not None and configured.get_secret_value()
            else settings.secret_key.get_secret_value()
        )
        digest = hashlib.sha256(
            b"humisense:connector-credentials:v1:" + source.encode("utf-8")
        ).digest()
        return cls(base64.urlsafe_b64encode(digest))

    def encrypt_text(self, value: str) -> str:
        return self._fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def decrypt_text(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError) as exc:
            raise ConfigurationError(
                "Connector credentials could not be decrypted. "
                "Check CONNECTOR_ENCRYPTION_KEY."
            ) from exc

    def encrypt_json(self, value: dict[str, Any]) -> str:
        return self.encrypt_text(json.dumps(value, separators=(",", ":"), sort_keys=True))

    def decrypt_json(self, token: str) -> dict[str, Any]:
        try:
            decoded = json.loads(self.decrypt_text(token))
        except json.JSONDecodeError as exc:
            raise ConfigurationError("Connector credentials are malformed.") from exc
        if not isinstance(decoded, dict):
            raise ConfigurationError("Connector credentials are malformed.")
        return {str(key): str(value) for key, value in decoded.items()}
