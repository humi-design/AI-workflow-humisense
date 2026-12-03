"""JWT access tokens signed with a server-side secret."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.core.errors import UnauthorizedError


class TokenPayload(BaseModel):
    sub: str
    org: str = Field(min_length=1)
    roles: list[str] = Field(default_factory=list)
    iss: str
    aud: str
    iat: int
    exp: int
    jti: str
    typ: str = "access"


def create_access_token(
    *,
    subject: str,
    organization_id: str,
    roles: list[str] | None = None,
    expires_delta: timedelta | None = None,
    settings: Settings | None = None,
) -> str:
    if not subject or not organization_id:
        raise ValueError("subject and organization_id are required")
    settings = settings or get_settings()
    now = datetime.now(UTC)
    expires_at = now + (expires_delta or timedelta(minutes=settings.access_token_ttl_minutes))
    claims = {
        "sub": subject,
        "org": organization_id,
        "roles": roles or [],
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": uuid.uuid4().hex,
        "typ": "access",
    }
    return jwt.encode(
        claims,
        settings.secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str, settings: Settings | None = None) -> TokenPayload:
    settings = settings or get_settings()
    try:
        claims = jwt.decode(
            token,
            settings.secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": ["exp", "iat", "sub", "iss", "aud", "org"]},
        )
        payload = TokenPayload.model_validate(claims)
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise UnauthorizedError("The access token is invalid or expired.") from exc
    if payload.typ != "access":
        raise UnauthorizedError("The token type is not accepted.")
    return payload
