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
LLMProviderName = Literal["openai", "anthropic", "groq", "gemini"]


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
    frontend_url: str = "http://localhost:5173"
    enable_docs: bool = True

    # --- Security ----------------------------------------------------------
    secret_key: SecretStr = Field(min_length=32)
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    jwt_issuer: str = "humisense-brain"
    jwt_audience: str = "humisense-brain-api"
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_ttl_days: int = Field(default=30, ge=1, le=90)
    password_reset_ttl_minutes: int = Field(default=30, ge=5, le=1440)
    email_verification_ttl_hours: int = Field(default=24, ge=1, le=168)
    invitation_ttl_days: int = Field(default=7, ge=1, le=30)
    require_email_verification: bool = False
    mfa_enabled: bool = True
    mfa_issuer: str = "Humisense Brain"
    mfa_challenge_ttl_minutes: int = Field(default=5, ge=1, le=15)
    mfa_recovery_code_count: int = Field(default=10, ge=5, le=20)
    step_up_ttl_minutes: int = Field(default=10, ge=1, le=30)
    webauthn_enabled: bool = True
    webauthn_rp_id: str = "localhost"
    webauthn_rp_name: str = "Humisense Brain"
    webauthn_origin: str | None = None
    refresh_cookie_name: str = "humisense_refresh"
    csrf_cookie_name: str = "humisense_csrf"
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str | None = None
    connector_encryption_key: SecretStr | None = None
    connector_allow_private_networks: bool = False
    connector_allow_insecure_http: bool = False
    max_request_bytes: int = Field(default=32_000_000, ge=1024, le=200_000_000)
    trust_forwarded_headers: bool = False
    trusted_proxy_ips: Annotated[list[str], NoDecode] = Field(default_factory=list)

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

    # --- Authentication abuse protection ----------------------------------
    auth_rate_limit_enabled: bool = True
    login_ip_limit: int = Field(default=10, ge=1, le=100)
    login_ip_window_minutes: int = Field(default=15, ge=1, le=1440)
    login_account_limit: int = Field(default=5, ge=1, le=50)
    login_account_window_minutes: int = Field(default=15, ge=1, le=1440)
    login_lockout_minutes: int = Field(default=15, ge=1, le=1440)
    login_lockout_max_minutes: int = Field(default=60, ge=1, le=1440)
    registration_ip_limit: int = Field(default=5, ge=1, le=100)
    registration_ip_window_minutes: int = Field(default=60, ge=1, le=1440)
    password_reset_ip_limit: int = Field(default=5, ge=1, le=100)
    password_reset_email_limit: int = Field(default=3, ge=1, le=50)
    password_reset_window_minutes: int = Field(default=60, ge=1, le=1440)
    email_verification_limit: int = Field(default=5, ge=1, le=100)
    email_verification_window_minutes: int = Field(default=60, ge=1, le=1440)
    invitation_accept_ip_limit: int = Field(default=10, ge=1, le=100)
    invitation_accept_window_minutes: int = Field(default=60, ge=1, le=1440)
    mfa_verify_limit: int = Field(default=5, ge=1, le=50)
    mfa_verify_window_minutes: int = Field(default=5, ge=1, le=60)
    refresh_ip_limit: int = Field(default=60, ge=1, le=1000)
    refresh_window_minutes: int = Field(default=1, ge=1, le=60)

    # --- Email outbox ------------------------------------------------------
    email_transport: Literal["smtp", "console"] = "console"
    email_from_address: str = "no-reply@humisense.local"
    email_from_name: str = "Humisense Brain"
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    smtp_timeout_seconds: float = Field(default=15.0, gt=0, le=120)
    email_outbox_batch_size: int = Field(default=50, ge=1, le=500)
    email_outbox_max_attempts: int = Field(default=5, ge=1, le=20)
    email_outbox_retry_base_seconds: int = Field(default=60, ge=5, le=86400)
    email_outbox_retry_max_seconds: int = Field(default=3600, ge=60, le=604800)
    email_dedup_window_minutes: int = Field(default=5, ge=0, le=1440)
    security_alert_email_enabled: bool = False

    # --- Documents ---------------------------------------------------------
    document_storage_path: str = str(BACKEND_ROOT / "var" / "documents")
    document_max_bytes: int = Field(default=25_000_000, ge=1, le=100_000_000)
    document_allowed_mime_types: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "application/pdf",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "text/csv",
            "text/plain",
            "image/png",
            "image/jpeg",
        ]
    )

    # --- Logging -----------------------------------------------------------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: LogFormat = "json"
    request_id_header: str = "X-Request-ID"
    log_sink_url: str | None = None
    log_sink_token: SecretStr | None = None
    log_sink_timeout_seconds: float = Field(default=10.0, gt=0, le=60)

    # --- Observability and operations --------------------------------------
    metrics_enabled: bool = True
    metrics_token: SecretStr | None = None
    task_heartbeat_stale_minutes: int = Field(default=90, ge=5, le=10080)
    retention_enabled: bool = True
    retention_dry_run: bool = True

    # --- ML intelligence ---------------------------------------------------
    ml_artifact_path: str = str(BACKEND_ROOT / "var" / "ml-artifacts")
    ml_max_window_days: int = Field(default=90, ge=1, le=3650)
    ml_max_points_per_series: int = Field(default=20000, ge=100, le=500000)
    ml_min_anomaly_points: int = Field(default=30, ge=10, le=100000)
    ml_min_forecast_points: int = Field(default=30, ge=10, le=100000)
    ml_min_classification_rows: int = Field(default=200, ge=20, le=1000000)
    ml_dedupe_window_minutes: int = Field(default=60, ge=0, le=10080)
    ml_cooldown_minutes: int = Field(default=30, ge=0, le=10080)
    ml_max_findings_per_machine_hour: int = Field(default=10, ge=1, le=1000)
    ml_forecast_horizon: int = Field(default=24, ge=1, le=1000)
    ml_isolation_forest_estimators: int = Field(default=100, ge=10, le=1000)
    ml_training_max_seconds: int = Field(default=120, ge=5, le=3600)

    # --- Industrial Copilot -------------------------------------------------
    copilot_enabled: bool = True
    copilot_max_window_days: int = Field(default=90, ge=1, le=3650)
    copilot_max_evidence_items: int = Field(default=40, ge=5, le=200)
    copilot_max_evidence_chars: int = Field(default=12000, ge=2000, le=100000)
    copilot_max_conversation_messages: int = Field(default=20, ge=2, le=100)
    copilot_max_tags: int = Field(default=12, ge=1, le=100)
    copilot_max_documents: int = Field(default=5, ge=1, le=20)
    copilot_max_document_chars: int = Field(default=1500, ge=200, le=20000)
    copilot_shift_hours: int = Field(default=8, ge=1, le=24)
    copilot_action_expiry_hours: int = Field(default=168, ge=1, le=2160)
    copilot_llm_max_tokens: int = Field(default=1200, ge=200, le=8192)
    copilot_llm_temperature: float = Field(default=0.1, ge=0.0, le=1.0)

    # --- AI Companion -------------------------------------------------------
    companion_enabled: bool = True
    companion_retention_days: int = Field(default=90, ge=1, le=3650)
    companion_max_context_items: int = Field(default=24, ge=3, le=100)
    companion_max_context_chars: int = Field(default=16000, ge=2000, le=100000)
    companion_max_item_chars: int = Field(default=1200, ge=200, le=10000)
    companion_max_history_messages: int = Field(default=16, ge=2, le=100)
    companion_max_conversations: int = Field(default=5, ge=1, le=20)
    companion_max_work_items: int = Field(default=8, ge=1, le=50)
    companion_max_tasks: int = Field(default=8, ge=1, le=50)
    companion_max_documents: int = Field(default=4, ge=1, le=20)
    companion_max_knowledge: int = Field(default=6, ge=1, le=30)
    companion_max_decisions: int = Field(default=6, ge=1, le=30)
    companion_industrial_window_hours: int = Field(default=24, ge=1, le=720)
    companion_llm_max_tokens: int = Field(default=1000, ge=200, le=8192)
    companion_llm_temperature: float = Field(default=0.2, ge=0.0, le=1.0)
    companion_action_expiry_hours: int = Field(default=168, ge=1, le=2160)

    # --- Organizational memory ---------------------------------------------
    memory_embedding_provider: Literal["openai", "gemini"] | None = None
    memory_embedding_model: str | None = None
    memory_embedding_dimensions: int = Field(default=384, ge=64, le=4096)
    memory_chunk_chars: int = Field(default=1600, ge=200, le=20000)
    memory_chunk_overlap_chars: int = Field(default=200, ge=0, le=2000)
    memory_max_chunks_per_record: int = Field(default=100, ge=1, le=1000)
    memory_max_content_chars: int = Field(default=200_000, ge=1000, le=2_000_000)
    memory_search_limit: int = Field(default=20, ge=1, le=100)
    memory_context_limit: int = Field(default=8, ge=1, le=50)
    memory_context_chars: int = Field(default=4000, ge=500, le=20000)

    production_enabled: bool = True
    production_stale_after_seconds: int = Field(default=900, ge=30, le=86400)
    production_quality_alert_enabled: bool = True
    production_ml_alert_lookback_hours: int = Field(default=24, ge=1, le=720)
    production_shift_hours: int = Field(default=8, ge=1, le=24)
    production_max_trend_points: int = Field(default=20000, ge=100, le=200000)

    # --- LLM providers (keys only; no provider is called during boot) ------
    default_llm_provider: LLMProviderName = "openai"
    llm_allow_private_networks: bool = False
    llm_allow_insecure_http: bool = False
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-sonnet-4-5"
    groq_api_key: SecretStr | None = None
    groq_model: str = "llama-3.3-70b-versatile"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.0-flash"
    llm_timeout_seconds: float = Field(default=60.0, gt=0, le=600)
    llm_max_output_tokens: int = Field(default=1024, ge=1, le=32768)
    llm_temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_retry_base_delay_seconds: float = Field(default=0.5, ge=0.0, le=30.0)
    llm_retry_max_delay_seconds: float = Field(default=5.0, ge=0.0, le=60.0)
    llm_circuit_failure_threshold: int = Field(default=3, ge=1, le=20)
    llm_circuit_cooldown_seconds: int = Field(default=60, ge=1, le=3600)

    @field_validator(
        "cors_origins",
        "allowed_hosts",
        "trusted_proxy_ips",
        "document_allowed_mime_types",
        mode="before",
    )
    @classmethod
    def _parse_list(cls, value: object) -> object:
        return _split_csv(value)

    @field_validator("cookie_domain", mode="before")
    @classmethod
    def _empty_domain_to_none(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("log_sink_url")
    @classmethod
    def _validate_log_sink(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.startswith("https://"):
            raise ValueError("LOG_SINK_URL must use HTTPS")
        return value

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
        if self.max_request_bytes < self.document_max_bytes:
            raise ValueError("MAX_REQUEST_BYTES must be at least DOCUMENT_MAX_BYTES")
        if self.environment == "production":
            if self.debug:
                raise ValueError("DEBUG must be disabled in production")
            if "*" in self.cors_origins:
                raise ValueError("Explicit CORS origins are required in production")
            local_hosts = {"*", "localhost", "127.0.0.1", "testserver"}
            if any(host in local_hosts for host in self.allowed_hosts):
                raise ValueError("Production allowed hosts must be explicit public hostnames")
            if "change-me" in (make_url(self.database_url).password or ""):
                raise ValueError("The production database password must be replaced")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be enabled in production")
            if self.cookie_samesite == "none" and not self.cookie_secure:
                raise ValueError("SameSite=None cookies require COOKIE_SECURE")
            if self.email_transport == "smtp" and not self.smtp_host:
                raise ValueError("SMTP_HOST is required when EMAIL_TRANSPORT=smtp")
            if self.email_transport == "smtp" and not (self.smtp_use_tls or self.smtp_use_ssl):
                raise ValueError("SMTP must use TLS or SSL in production")
            if self.trust_forwarded_headers and not self.trusted_proxy_ips:
                raise ValueError("TRUSTED_PROXY_IPS is required when TRUST_FORWARDED_HEADERS=true")
            if self.llm_allow_insecure_http:
                raise ValueError("LLM_ALLOW_INSECURE_HTTP must be disabled in production")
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
