"""Password hashing (Argon2id via pwdlib)."""

from __future__ import annotations

from pwdlib import PasswordHash

MIN_PASSWORD_LENGTH = 10

_password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long")
    return _password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    if not password or not hashed_password:
        return False
    try:
        return _password_hash.verify(password, hashed_password)
    except Exception:
        # Malformed hashes must fail closed, never raise into the request path.
        return False
