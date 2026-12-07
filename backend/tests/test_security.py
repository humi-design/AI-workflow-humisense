"""Password, token and tenant-context tests."""

from __future__ import annotations

from datetime import timedelta

import jwt
import pytest

from app.core.errors import ForbiddenError, UnauthorizedError
from app.security import (
    Principal,
    create_access_token,
    decode_access_token,
    ensure_organization_access,
    hash_password,
    verify_password,
)
from tests.conftest import build_settings


def test_password_hash_roundtrip() -> None:
    hashed = hash_password("correct horse battery staple")
    assert hashed != "correct horse battery staple"
    assert verify_password("correct horse battery staple", hashed) is True
    assert verify_password("wrong password", hashed) is False


def test_password_minimum_length() -> None:
    with pytest.raises(ValueError):
        hash_password("short")


def test_malformed_hash_fails_closed() -> None:
    assert verify_password("anything", "not-a-hash") is False


def test_access_token_roundtrip() -> None:
    settings = build_settings()
    token = create_access_token(
        subject="user-1",
        organization_id="org-1",
        roles=["operator"],
        settings=settings,
    )
    payload = decode_access_token(token, settings)
    assert payload.sub == "user-1"
    assert payload.org == "org-1"
    assert payload.roles == ["operator"]
    assert payload.iss == settings.jwt_issuer
    assert payload.aud == settings.jwt_audience


def test_expired_token_is_rejected() -> None:
    settings = build_settings()
    token = create_access_token(
        subject="user-1",
        organization_id="org-1",
        expires_delta=timedelta(seconds=-10),
        settings=settings,
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(token, settings)


def test_tampered_token_is_rejected() -> None:
    settings = build_settings()
    token = create_access_token(
        subject="user-1", organization_id="org-1", settings=settings
    )
    tampered = token[:-2] + ("aa" if token[-2:] != "aa" else "bb")
    with pytest.raises(UnauthorizedError):
        decode_access_token(tampered, settings)


def test_token_from_another_audience_is_rejected() -> None:
    issuer_settings = build_settings()
    other_settings = build_settings(jwt_audience="other-api")
    token = create_access_token(
        subject="user-1", organization_id="org-1", settings=issuer_settings
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(token, other_settings)


def test_token_from_another_issuer_is_rejected() -> None:
    settings = build_settings()
    other_settings = build_settings(jwt_issuer="https://other-issuer.example")
    token = create_access_token(
        subject="user-1", organization_id="org-1", settings=other_settings
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(token, settings)


def test_token_signed_with_another_algorithm_is_rejected() -> None:
    settings = build_settings()
    now = __import__("datetime").datetime.now(__import__("datetime").UTC)
    claims = {
        "sub": "user-1",
        "org": "org-1",
        "roles": [],
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
        "jti": "test-jti",
        "typ": "access",
    }
    token = jwt.encode(
        claims,
        settings.secret_key.get_secret_value(),
        algorithm="HS384",
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(token, settings)


def test_token_requires_organization() -> None:
    with pytest.raises(ValueError):
        create_access_token(subject="user-1", organization_id="")


def test_principal_requires_explicit_identity() -> None:
    with pytest.raises(ValueError):
        Principal(user_id="", organization_id="org-1")
    with pytest.raises(ValueError):
        Principal(user_id="user-1", organization_id="")


def test_tenant_access_guard() -> None:
    principal = Principal(user_id="user-1", organization_id="org-1")
    ensure_organization_access(principal, "org-1")
    with pytest.raises(ForbiddenError):
        ensure_organization_access(principal, "org-2")
    with pytest.raises(ForbiddenError):
        ensure_organization_access(principal, "")


def test_roles_are_checked_explicitly() -> None:
    principal = Principal(user_id="user-1", organization_id="org-1", roles=("admin",))
    assert principal.has_role("admin") is True
    assert principal.has_role("owner") is False


def test_cors_preflight_allows_csrf_header(client) -> None:
    response = client.options(
        "/api/v1/auth/refresh",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-csrf-token",
        },
    )
    assert response.status_code == 200
    assert "x-csrf-token" in response.headers["access-control-allow-headers"].lower()
