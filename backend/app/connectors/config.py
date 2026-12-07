"""Validated connector configuration models.

Configuration is non-secret. Credentials are supplied separately and are
encrypted before they are persisted.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ConnectorConfigBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    create_work_items: bool = True
    max_attempts: int = Field(default=3, ge=1, le=10)
    retry_backoff_seconds: int = Field(default=60, ge=1, le=86400)
    timeout_seconds: float = Field(default=20.0, gt=0, le=120)


class CsvConnectorConfig(ConnectorConfigBase):
    source: str = Field(default="csv", min_length=1, max_length=80)
    event_type: str = Field(default="csv.row", min_length=1, max_length=80)
    id_field: str = Field(default="id", min_length=1, max_length=80)
    title_field: str = Field(default="title", min_length=1, max_length=80)
    description_field: str = Field(default="description", min_length=1, max_length=80)
    occurred_at_field: str = Field(default="occurred_at", min_length=1, max_length=80)
    priority_field: str = Field(default="priority", min_length=1, max_length=80)
    category_field: str = Field(default="category", min_length=1, max_length=80)
    delimiter: str = Field(default=",", min_length=1, max_length=1)
    max_rows: int = Field(default=5000, ge=1, le=50000)
    max_bytes: int = Field(default=5_000_000, ge=1, le=50_000_000)


class WebhookConnectorConfig(ConnectorConfigBase):
    source: str = Field(default="webhook", min_length=1, max_length=80)
    event_type: str = Field(default="webhook.event", min_length=1, max_length=80)
    signature_header: str = Field(default="X-Humisense-Signature", min_length=1, max_length=120)
    timestamp_header: str | None = Field(default="X-Humisense-Timestamp", max_length=120)
    tolerance_seconds: int = Field(default=300, ge=0, le=86400)
    max_bytes: int = Field(default=1_000_000, ge=1, le=10_000_000)


class EmailConnectorConfig(ConnectorConfigBase):
    provider: str = Field(default="imap", pattern="^(imap|graph|gmail)$")
    mailbox: str = Field(default="INBOX", min_length=1, max_length=160)
    imap_host: str | None = Field(default=None, max_length=255)
    imap_port: int = Field(default=993, ge=1, le=65535)
    use_ssl: bool = True
    max_messages: int = Field(default=50, ge=1, le=500)
    max_bytes: int = Field(default=2_000_000, ge=1, le=10_000_000)
    graph_user: str | None = Field(default=None, max_length=255)
    gmail_user: str | None = Field(default=None, max_length=255)
    mark_seen: bool = False


class TeamsConnectorConfig(ConnectorConfigBase):
    tenant_id: str | None = Field(default=None, max_length=255)
    team_id: str | None = Field(default=None, max_length=255)
    channel_id: str | None = Field(default=None, max_length=255)
    webhook_client_state: str | None = Field(default=None, max_length=255)
    max_messages: int = Field(default=50, ge=1, le=500)
    max_bytes: int = Field(default=1_000_000, ge=1, le=10_000_000)


class SlackConnectorConfig(ConnectorConfigBase):
    workspace_id: str | None = Field(default=None, max_length=255)
    channel_id: str | None = Field(default=None, max_length=255)
    max_messages: int = Field(default=50, ge=1, le=500)
    max_bytes: int = Field(default=1_000_000, ge=1, le=10_000_000)
    signature_tolerance_seconds: int = Field(default=300, ge=0, le=3600)


class WhatsAppConnectorConfig(ConnectorConfigBase):
    business_account_id: str | None = Field(default=None, max_length=255)
    phone_number_id: str | None = Field(default=None, max_length=255)
    verify_token: str | None = Field(default=None, max_length=255)
    max_bytes: int = Field(default=1_000_000, ge=1, le=10_000_000)
    api_version: str = Field(default="v21.0", max_length=20)


class CanaryConnectorConfig(ConnectorConfigBase):
    """Canary Views Read API 21.4 connection configuration.

    ``base_url`` is the only required network field. ``historian_host`` and
    ``historian_port`` are accepted as a convenience for cPanel deployments
    where a full URL is awkward to type; the service composes the URL.
    """

    base_url: str | None = Field(default=None, max_length=500)
    historian_host: str | None = Field(default=None, max_length=255)
    historian_port: int | None = Field(default=None, ge=1, le=65535)
    api_version: str = Field(default="v2", pattern="^v2$")
    site_id: str | None = Field(default=None, max_length=255)
    view: str | None = Field(default=None, max_length=255)
    asset_type: str | None = Field(default=None, max_length=255)
    asset_instance: str | None = Field(default=None, max_length=500)
    auth_method: str = Field(default="auto", pattern="^(auto|anonymous|windows|access_token)$")
    tls_verify: bool = True
    tls_ca_cert_path: str | None = Field(default=None, max_length=500)
    connect_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    max_retries: int = Field(default=2, ge=0, le=5)
    retry_backoff_seconds: float = Field(default=0.5, ge=0, le=30)
    token_ttl_seconds: int = Field(default=240, ge=30, le=300)
    tags: list[str] = Field(default_factory=list, max_length=2000)
    path: str = Field(default="", max_length=1000)
    deep: bool = True
    search: str = Field(default="", max_length=255)
    start_time: str | None = Field(default=None, max_length=80)
    end_time: str | None = Field(default=None, max_length=80)
    aggregate_name: str | None = Field(default=None, max_length=80)
    aggregate_interval: str | None = Field(default=None, max_length=40)
    use_tag_data2: bool = False
    include_quality: bool = True
    include_bounds: bool = False
    max_size: int = Field(default=5000, ge=1, le=100_000)
    max_tags: int = Field(default=5000, ge=1, le=100_000)
    max_batches: int = Field(default=20, ge=1, le=1000)
    historical_window_hours: int = Field(default=24, ge=1, le=8760)
    historical_batch_seconds: int = Field(default=3600, ge=60, le=86400)
    live_mode: str = Field(default="AllValues", pattern="^(AllValues|LastValue)$")
    live_interval_seconds: int = Field(default=15, ge=5, le=3600)
    expected_interval_seconds: int = Field(default=60, ge=1, le=86400)
    delayed_after_seconds: int = Field(default=180, ge=1, le=604800)
    stale_after_seconds: int = Field(default=900, ge=1, le=2592000)


class CanarySimulatedConnectorConfig(CanaryConnectorConfig):
    """Development-only Canary simulator. Every reading is labelled SIMULATED."""

    scenario: str = Field(
        default="normal",
        pattern="^(normal|drift|missing|poor_quality|outlier|mixed)$",
    )
    seed: int = Field(default=42, ge=0, le=2_147_483_647)
    history_hours: int = Field(default=24, ge=1, le=720)
    sample_interval_seconds: int = Field(default=60, ge=5, le=3600)
    base_url: str | None = Field(default="simulated://canary")
    tags: list[str] = Field(default_factory=list, max_length=2000)


class RestConnectorConfig(ConnectorConfigBase):
    base_url: str = Field(min_length=8, max_length=500)
    path: str = Field(default="", max_length=500)
    method: str = Field(default="GET", pattern="^(GET|POST)$")
    auth_type: str = Field(default="none", pattern="^(none|api_key|bearer|basic)$")
    api_key_header: str = Field(default="X-API-Key", max_length=80)
    headers: dict[str, str] = Field(default_factory=dict)
    query_params: dict[str, str] = Field(default_factory=dict)
    records_path: str | None = Field(default=None, max_length=120)
    id_field: str = Field(default="id", max_length=80)
    title_field: str = Field(default="title", max_length=80)
    description_field: str = Field(default="description", max_length=80)
    occurred_at_field: str = Field(default="occurred_at", max_length=80)
    event_type: str = Field(default="rest.record", min_length=1, max_length=80)
    source: str = Field(default="rest", min_length=1, max_length=80)
    field_map: dict[str, str] = Field(default_factory=dict)
    cursor_param: str | None = Field(default=None, max_length=80)
    cursor_field: str | None = Field(default=None, max_length=80)
    page_size_param: str | None = Field(default=None, max_length=80)
    page_size: int = Field(default=100, ge=1, le=1000)
    max_pages: int = Field(default=1, ge=1, le=20)
    timeout_seconds: float = Field(default=15.0, gt=0, le=120)


class ErpConnectorConfig(RestConnectorConfig):
    system: str = Field(default="generic", max_length=80)
    entity: str = Field(default="work_orders", max_length=80)


class CrmConnectorConfig(RestConnectorConfig):
    system: str = Field(default="generic", max_length=80)
    entity: str = Field(default="activities", max_length=80)


class CustomConnectorConfig(RestConnectorConfig):
    description: str | None = Field(default=None, max_length=500)


class OpcUaConnectorConfig(ConnectorConfigBase):
    endpoint: str | None = Field(default=None, max_length=255)
    security_policy: str = Field(default="Basic256Sha256", max_length=80)
    security_mode: str = Field(default="SignAndEncrypt", pattern="^(None|Sign|SignAndEncrypt)$")
    certificate_path: str | None = Field(default=None, max_length=500)
    private_key_path: str | None = Field(default=None, max_length=500)
    server_certificate_path: str | None = Field(default=None, max_length=500)
    node_ids: list[str] = Field(default_factory=list, max_length=500)
    namespace_uri: str | None = Field(default=None, max_length=255)
    timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    max_nodes: int = Field(default=200, ge=1, le=1000)


class MqttConnectorConfig(ConnectorConfigBase):
    broker_url: str | None = Field(default=None, max_length=255)
    topic: str | None = Field(default=None, max_length=255)
    client_id: str | None = Field(default=None, max_length=160)
    qos: int = Field(default=1, ge=0, le=2)
    use_tls: bool = True
    ca_cert_path: str | None = Field(default=None, max_length=500)
    allow_wildcards: bool = False
    max_messages: int = Field(default=100, ge=1, le=1000)
    max_seconds: float = Field(default=5.0, gt=0, le=60)
    max_payload_bytes: int = Field(default=1_000_000, ge=1, le=10_000_000)


class OtherConnectorConfig(ConnectorConfigBase):
    description: str | None = Field(default=None, max_length=500)


PreparedConfig = (
    EmailConnectorConfig
    | TeamsConnectorConfig
    | SlackConnectorConfig
    | WhatsAppConnectorConfig
    | ErpConnectorConfig
    | CrmConnectorConfig
    | CustomConnectorConfig
    | RestConnectorConfig
)


def config_for_type(connector_type: str) -> type[BaseModel]:
    """Return the configuration model for a connector key."""
    models: dict[str, type[BaseModel]] = {
        "csv": CsvConnectorConfig,
        "webhook": WebhookConnectorConfig,
        "email": EmailConnectorConfig,
        "teams": TeamsConnectorConfig,
        "slack": SlackConnectorConfig,
        "whatsapp_business": WhatsAppConnectorConfig,
        "canary": CanaryConnectorConfig,
        "canary_simulated": CanarySimulatedConnectorConfig,
        "erp": ErpConnectorConfig,
        "crm": CrmConnectorConfig,
        "custom": CustomConnectorConfig,
        "opcua": OpcUaConnectorConfig,
        "mqtt": MqttConnectorConfig,
        "other": OtherConnectorConfig,
        "rest": RestConnectorConfig,
    }
    return models.get(connector_type, ConnectorConfigBase)


def safe_config_dump(config: BaseModel) -> dict[str, Any]:
    return config.model_dump(mode="json")
