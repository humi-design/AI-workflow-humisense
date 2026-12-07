"""TOTP and recovery-code primitives with no third-party runtime dependency."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote, urlencode


def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def normalize_totp_secret(secret: str) -> bytes:
    padding = "=" * ((8 - len(secret) % 8) % 8)
    return base64.b32decode(secret.upper() + padding)


def provisioning_uri(*, secret: str, account_name: str, issuer: str) -> str:
    label = quote(f"{issuer}:{account_name}", safe="")
    params = urlencode(
        {
            "secret": secret,
            "issuer": issuer,
            "algorithm": "SHA1",
            "digits": 6,
            "period": 30,
        }
    )
    return f"otpauth://totp/{label}?{params}"


def generate_totp(secret: str, *, timestamp: int | None = None, step: int = 30) -> str:
    counter = int((timestamp or time.time()) // step)
    key = normalize_totp_secret(secret)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{code % 1_000_000:06d}"


def verify_totp(
    secret: str, code: str, *, timestamp: int | None = None, window: int = 1, step: int = 30
) -> bool:
    normalized = code.strip().replace(" ", "")
    if len(normalized) != 6 or not normalized.isdigit():
        return False
    now = timestamp or int(time.time())
    for offset in range(-window, window + 1):
        if hmac.compare_digest(
            generate_totp(secret, timestamp=now + offset * step, step=step), normalized
        ):
            return True
    return False


def generate_recovery_codes(count: int) -> list[str]:
    return [secrets.token_hex(5).upper() for _ in range(count)]


def hash_recovery_code(code: str) -> str:
    normalized = code.replace("-", "").replace(" ", "").strip().upper()
    return hashlib.sha256(f"humisense:mfa-recovery:{normalized}".encode()).hexdigest()
