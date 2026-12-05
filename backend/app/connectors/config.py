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
    signature_header: str = Field(
        default="X-Humisense-Signature", min_length=1, max_length=120
    )
    timestamp_header: str | None = Field(default="X-Humisense-Timestamp", max_length=120)
    tolerance_seconds: int = Field(default=300, ge=0, le=86400)
    max_bytes: int = Field(default=1_000_000, ge=1, le=10_000_000)


class EmailConnectorConfig(ConnectorConfigBase):
    mailbox: str = Field(default="INBOX", min_length=1, max_length=160)
    imap_host: str | None = Field(default=None, max_length=255)
    imap_port: int = Field(default=993, ge=1, le=65535)
    use_ssl: bool = True


class TeamsConnectorConfig(ConnectorConfigBase):
    tenant_id: str | None = Field(default=None, max_length=255)
    team_id: str | None = Field(default=None, max_length=255)
    channel_id: str | None = Field(default=None, max_length=255)


class SlackConnectorConfig(ConnectorConfigBase):
    workspace_id: str | None = Field(default=None, max_length=255)
    channel_id: str | None = Field(default=None, max_length=255)


class WhatsAppConnectorConfig(ConnectorConfigBase):
    business_account_id: str | None = Field(default=None, max_length=255)
    phone_number_id: str | None = Field(default=None, max_length=255)


class CanaryConnectorConfig(ConnectorConfigBase):
    base_url: str | None = Field(default=None, max_length=255)
    site_id: str | None = Field(default=None, max_length=255)


class ErpConnectorConfig(ConnectorConfigBase):
    system: str | None = Field(default=None, max_length=80)
    base_url: str | None = Field(default=None, max_length=255)


class CrmConnectorConfig(ConnectorConfigBase):
    system: str | None = Field(default=None, max_length=80)
    base_url: str | None = Field(default=None, max_length=255)


class CustomConnectorConfig(ConnectorConfigBase):
    base_url: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=500)


class OpcUaConnectorConfig(ConnectorConfigBase):
    endpoint: str | None = Field(default=None, max_length=255)
    security_policy: str = Field(default="Basic256Sha256", max_length=80)


class MqttConnectorConfig(ConnectorConfigBase):
    broker_url: str | None = Field(default=None, max_length=255)
    topic: str | None = Field(default=None, max_length=255)
    client_id: str | None = Field(default=None, max_length=160)


class OtherConnectorConfig(ConnectorConfigBase):
    description: str | None = Field(default=None, max_length=500)


class RestConnectorConfig(ConnectorConfigBase):
    base_url: str | None = Field(default=None, max_length=255)
    path: str | None = Field(default=None, max_length=255)
    method: str = Field(default="GET", max_length=10)
    cursor_field: str | None = Field(default=None, max_length=80)


PreparedConfig = (
    EmailConnectorConfig
    | TeamsConnectorConfig
    | SlackConnectorConfig
    | WhatsAppConnectorConfig
    | CanaryConnectorConfig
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
