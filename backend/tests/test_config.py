"""Settings validation tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from tests.conftest import TEST_DATABASE_URL, TEST_SECRET_KEY


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "secret_key": TEST_SECRET_KEY,
        "database_url": TEST_DATABASE_URL,
        "environment": "test",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def test_comma_separated_origins_are_split() -> None:
    settings = make_settings(cors_origins="http://a.test, http://b.test")
    assert settings.cors_origins == ["http://a.test", "http://b.test"]


def test_json_array_origins_are_accepted() -> None:
    settings = make_settings(cors_origins='["http://a.test", "http://b.test"]')
    assert settings.cors_origins == ["http://a.test", "http://b.test"]


def test_empty_origins_becomes_empty_list() -> None:
    assert make_settings(cors_origins="").cors_origins == []


def test_database_url_must_be_mysql() -> None:
    with pytest.raises(ValidationError):
        make_settings(database_url="sqlite+aiosqlite:///./test.db")


def test_database_url_must_use_async_driver() -> None:
    with pytest.raises(ValidationError):
        make_settings(database_url="mysql+pymysql://user:pass@localhost:3306/db")


def test_database_url_requires_database_name() -> None:
    with pytest.raises(ValidationError):
        make_settings(database_url="mysql+aiomysql://user:pass@localhost:3306")


def test_secret_key_minimum_length() -> None:
    with pytest.raises(ValidationError):
        make_settings(secret_key="too-short")


def test_database_url_safe_masks_password() -> None:
    settings = make_settings()
    assert "humisense_dev_pw" not in settings.database_url_safe
    assert "***" in settings.database_url_safe


def test_production_rejects_debug() -> None:
    with pytest.raises(ValidationError):
        make_settings(
            environment="production",
            debug=True,
            cors_origins=["https://app.humisense.test"],
            allowed_hosts=["api.humisense.test"],
        )


def test_production_rejects_wildcard_cors() -> None:
    with pytest.raises(ValidationError):
        make_settings(
            environment="production",
            debug=False,
            cors_origins=["*"],
            allowed_hosts=["api.humisense.test"],
        )


def test_production_rejects_wildcard_hosts() -> None:
    with pytest.raises(ValidationError):
        make_settings(
            environment="production",
            debug=False,
            cors_origins=["https://app.humisense.test"],
            allowed_hosts=["*"],
        )


def test_wildcard_with_credentials_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(cors_origins=["*"], cors_allow_credentials=True)


def test_api_prefix_must_be_absolute() -> None:
    with pytest.raises(ValidationError):
        make_settings(api_v1_prefix="api/v1")


def test_production_valid_configuration() -> None:
    settings = make_settings(
        environment="production",
        debug=False,
        cors_origins=["https://app.humisense.test"],
        allowed_hosts=["api.humisense.test"],
        cookie_secure=True,
    )
    assert settings.is_production is True
    assert settings.docs_url == "/docs"


def test_production_rejects_insecure_llm_http() -> None:
    with pytest.raises(ValidationError):
        make_settings(
            environment="production",
            cors_origins=["https://app.humisense.test"],
            allowed_hosts=["api.humisense.test"],
            cookie_secure=True,
            llm_allow_insecure_http=True,
        )


def test_production_rejects_smtp_without_encryption() -> None:
    with pytest.raises(ValidationError):
        make_settings(
            environment="production",
            cors_origins=["https://app.humisense.test"],
            allowed_hosts=["api.humisense.test"],
            cookie_secure=True,
            email_transport="smtp",
            smtp_host="smtp.humisense.test",
            smtp_use_tls=False,
            smtp_use_ssl=False,
        )


def test_placeholder_secret_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(secret_key="replace-with-at-least-32-random-characters")


def test_production_rejects_local_allowed_hosts() -> None:
    with pytest.raises(ValidationError):
        make_settings(
            environment="production",
            debug=False,
            cors_origins=["https://app.humisense.test"],
            allowed_hosts=["localhost"],
        )


def test_production_rejects_placeholder_database_password() -> None:
    with pytest.raises(ValidationError):
        make_settings(
            environment="production",
            debug=False,
            cors_origins=["https://app.humisense.test"],
            allowed_hosts=["api.humisense.test"],
            database_url=("mysql+aiomysql://humisense:change-me@127.0.0.1:3306/humisense"),
        )


def test_empty_cookie_domain_becomes_none() -> None:
    assert make_settings(cookie_domain="").cookie_domain is None


def test_cookie_domain_is_trimmed() -> None:
    assert make_settings(cookie_domain=" .example.com ").cookie_domain == ".example.com"
