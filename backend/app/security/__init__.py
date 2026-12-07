"""Security primitives.

Identity comes only from verified bearer sessions and server-side membership
lookups, never from client-supplied tenant or role headers.
"""

from app.security.context import (
    UNTRUSTED_TENANT_HEADERS,
    Principal,
    ensure_organization_access,
)
from app.security.credentials import CredentialCipher
from app.security.passwords import hash_password, verify_password
from app.security.tokens import (
    TokenPayload,
    create_access_token,
    create_csrf_token,
    create_refresh_token,
    decode_access_token,
    hash_token,
)

__all__ = [
    "UNTRUSTED_TENANT_HEADERS",
    "CredentialCipher",
    "Principal",
    "TokenPayload",
    "create_access_token",
    "create_csrf_token",
    "create_refresh_token",
    "decode_access_token",
    "hash_token",
    "ensure_organization_access",
    "hash_password",
    "verify_password",
]
