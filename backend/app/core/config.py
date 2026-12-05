"""Centralised, validated application settings.

Every runtime knob is defined here exactly once. Values are read from the
process environment and, for local development only, from ``backend/.env``.
Settings are immutable so no module can mutate configuration at runtime.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url

BACKEND_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_FILE = BACKEND_ROOT / ".env"

Environment = Literal["local", "test", "staging", "production"]
LogFormat = Literal["json", "console"]
LLMProviderName = Literal["openai", "anthropic", "groq"]


def _split_csv(value: object) -> object:
    """Accept either a JSON list or a comma separated string."""
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return []
        if raw.startswith("["):
            try:
                return json.loads(raw)
            except json.JSONDecodeError as exc:  # pragma: no cover - defensive
                raise ValueError("Expected a JSON array or comma separated values") from exc
        return [item.strip() for item in raw.split(",") if item.strip()]
    return value


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=DEFAULT_ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Application -------------------------------------------------------
    app_name: str = "Humisense Brain API"
    app_version: str = "0.1.0"
    environment: Environment = "local"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    enable_docs: bool = True

    # --- Security ----------------------------------------------------------
    secret_key: SecretStr = Field(min_length=32)
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    jwt_issuer: str = "humisense-brain"
    jwt_audience: str = "humisense-brain-api"
    access_token_ttl_minutes: int = Field(default=30, ge=1, le=1440)
    connector_encryption_key: SecretStr | None = None

    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    cors_allow_credentials: bool = False
    allowed_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["localhost", "127.0.0.1", "testserver"]
    )

    # --- Database ----------------------------------------------------------
    database_url: str
    db_echo: bool = False
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_recycle_seconds: int = Field(default=1800, ge=60)
    db_connect_timeout_seconds: int = Field(default=5, ge=1, le=60)
    db_require_on_startup: bool = False
    health_db_timeout_seconds: float = Field(default=3.0, gt=0, le=30)

    # --- Logging -----------------------------------------------------------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: LogFormat = "json"
    request_id_header: str = "X-Request-ID"

    # --- LLM providers (keys only; no provider is called during boot) ------
    default_llm_provider: LLMProviderName = "openai"
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-sonnet-4-5"
    groq_api_key: SecretStr | None = None
    groq_model: str = "llama-3.3-70b-versatile"
    llm_timeout_seconds: float = Field(default=60.0, gt=0, le=600)

    @field_validator("cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def _parse_list(cls, value: object) -> object:
        return _split_csv(value)

    @field_validator("api_v1_prefix")
    @classmethod
    def _validate_prefix(cls, value: str) -> str:
        if not value.startswith("/") or value.endswith("/"):
            raise ValueError("API prefix must start with '/' and must not end with '/'")
        return value

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        url = make_url(value)
        if url.get_backend_name() != "mysql":
            raise ValueError("DATABASE_URL must target MySQL 8")
        if url.drivername != "mysql+aiomysql":
            raise ValueError("DATABASE_URL must use the mysql+aiomysql:// driver")
        if not url.database:
            raise ValueError("DATABASE_URL must include a database name")
        return value

    @model_validator(mode="after")
    def _validate_environment_policy(self) -> Settings:
        secret = self.secret_key.get_secret_value()
        if secret.startswith("replace-with") or secret in {"change-me", "changeme"}:
            raise ValueError("SECRET_KEY must be replaced with a generated value")

        if self.cors_allow_credentials and "*" in self.cors_origins:
            raise ValueError("CORS wildcard origins cannot be combined with credentials")
        if self.environment == "production":
            if self.debug:
                raise ValueError("DEBUG must be disabled in production")
            if "*" in self.cors_origins:
                raise ValueError("Explicit CORS origins are required in production")
            local_hosts = {"*", "localhost", "127.0.0.1", "testserver"}
            if any(host in local_hosts for host in self.allowed_hosts):
                raise ValueError(
                    "Production allowed hosts must be explicit public hostnames"
                )
            if "change-me" in (make_url(self.database_url).password or ""):
                raise ValueError("The production database password must be replaced")
        return self

    @property
    def database_url_safe(self) -> str:
        """Database URL with the password masked, safe for logs and errors."""
        return make_url(self.database_url).render_as_string(hide_password=True)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def docs_url(self) -> str | None:
        return "/docs" if self.enable_docs else None

    @property
    def openapi_url(self) -> str | None:
        return f"{self.api_v1_prefix}/openapi.json" if self.enable_docs else None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    return Settings()  # type: ignore[call-arg]


def reset_settings_cache() -> None:
    """Clear the settings cache (used by tests and tooling)."""
    get_settings.cache_clear()
