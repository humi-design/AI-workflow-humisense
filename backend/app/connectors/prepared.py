"""Prepared connector interfaces.

These adapters define the configuration and credential surface for sources
that Humisense will integrate next. They are deliberately not marked
operational: no vendor authentication or live API call has been implemented or
tested for them yet.
"""

from __future__ import annotations

from app.connectors.base import (
    ConnectorCapability,
    ConnectorContext,
    ConnectorDefinition,
    NormalizedRecord,
    RawRecord,
)
from app.connectors.config import (
    CanaryConnectorConfig,
    CrmConnectorConfig,
    CustomConnectorConfig,
    EmailConnectorConfig,
    ErpConnectorConfig,
    MqttConnectorConfig,
    OpcUaConnectorConfig,
    OtherConnectorConfig,
    RestConnectorConfig,
    SlackConnectorConfig,
    TeamsConnectorConfig,
    WhatsAppConnectorConfig,
)
from app.core.errors import NotImplementedFeatureError
from app.models.enums import ConnectorType

PREPARED_NOTE = (
    "Prepared interface only. Real authentication and vendor integration are "
    "not implemented or tested yet."
)


class PreparedConnector(ConnectorDefinition):
    operational = False
    status_note = PREPARED_NOTE

    async def authenticate(self, context: ConnectorContext):
        raise NotImplementedFeatureError(
            f"{self.display_name} authentication is not implemented yet."
        )

    async def fetch(self, context: ConnectorContext, cursor: str | None = None):
        raise NotImplementedFeatureError(
            f"{self.display_name} fetching is not implemented yet."
        )

    async def receive(
        self,
        context: ConnectorContext,
        payload: bytes,
        headers,
    ):
        raise NotImplementedFeatureError(
            f"{self.display_name} webhook receiving is not implemented yet."
        )

    def normalize(self, context: ConnectorContext, raw: RawRecord) -> NormalizedRecord:
        raise NotImplementedFeatureError(
            f"{self.display_name} normalization is not implemented yet."
        )


class EmailConnector(PreparedConnector):
    key = "email"
    connector_type = ConnectorType.EMAIL
    display_name = "Email"
    description = "Mailbox intake through IMAP and provider OAuth."
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.RECEIVE})
    credential_fields = ("username", "password")
    supports_polling = True
    config_model = EmailConnectorConfig


class TeamsConnector(PreparedConnector):
    key = "teams"
    connector_type = ConnectorType.TEAMS
    display_name = "Microsoft Teams"
    description = "Channel messages and approvals through Microsoft Graph."
    capabilities = frozenset({ConnectorCapability.RECEIVE, ConnectorCapability.READ})
    credential_fields = ("tenant_id", "client_id", "client_secret")
    supports_webhook = True
    config_model = TeamsConnectorConfig


class SlackConnector(PreparedConnector):
    key = "slack"
    connector_type = ConnectorType.SLACK
    display_name = "Slack"
    description = "Channel messages and interactive approvals through the Slack API."
    capabilities = frozenset({ConnectorCapability.RECEIVE, ConnectorCapability.READ})
    credential_fields = ("bot_token", "signing_secret")
    supports_webhook = True
    config_model = SlackConnectorConfig


class WhatsAppConnector(PreparedConnector):
    key = "whatsapp_business"
    connector_type = ConnectorType.WHATSAPP_BUSINESS
    display_name = "WhatsApp Business"
    description = "Inbound customer and field messages through the WhatsApp Business API."
    capabilities = frozenset({ConnectorCapability.RECEIVE, ConnectorCapability.READ})
    credential_fields = ("access_token", "app_secret", "verify_token")
    supports_webhook = True
    config_model = WhatsAppConnectorConfig


class CanaryConnector(PreparedConnector):
    key = "canary"
    connector_type = ConnectorType.CANARY
    display_name = "Canary Labs"
    description = "Historian tag and event retrieval from Canary Labs."
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = ("username", "password")
    supports_polling = True
    config_model = CanaryConnectorConfig


class ErpConnector(PreparedConnector):
    key = "erp"
    connector_type = ConnectorType.ERP
    display_name = "ERP"
    description = "Work orders, assets and maintenance records from ERP systems."
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = ("client_id", "client_secret")
    supports_polling = True
    config_model = ErpConnectorConfig


class CrmConnector(PreparedConnector):
    key = "crm"
    connector_type = ConnectorType.CRM
    display_name = "CRM"
    description = "Customer requests and service cases from CRM systems."
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = ("client_id", "client_secret")
    supports_polling = True
    config_model = CrmConnectorConfig


class CustomManufacturingConnector(PreparedConnector):
    key = "custom"
    connector_type = ConnectorType.CUSTOM
    display_name = "Custom manufacturing application"
    description = "Tenant-specific manufacturing systems with a bespoke adapter."
    capabilities = frozenset(
        {ConnectorCapability.READ, ConnectorCapability.POLL, ConnectorCapability.RECEIVE}
    )
    credential_fields = ("api_key",)
    supports_polling = True
    supports_webhook = True
    config_model = CustomConnectorConfig


class RestConnector(PreparedConnector):
    key = "rest"
    connector_type = ConnectorType.REST
    display_name = "REST API"
    description = "Cursor-based polling against a tenant REST endpoint."
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.POLL})
    credential_fields = ("api_key",)
    supports_polling = True
    config_model = RestConnectorConfig


class OpcUaConnector(PreparedConnector):
    key = "opcua"
    connector_type = ConnectorType.OPCUA
    display_name = "OPC-UA"
    description = "Industrial tag subscriptions and asset telemetry from OPC-UA servers."
    capabilities = frozenset(
        {ConnectorCapability.READ, ConnectorCapability.STREAM, ConnectorCapability.POLL}
    )
    credential_fields = ("username", "password")
    supports_polling = True
    config_model = OpcUaConnectorConfig


class MqttConnector(PreparedConnector):
    key = "mqtt"
    connector_type = ConnectorType.MQTT
    display_name = "MQTT"
    description = "Edge telemetry and asset events from an MQTT broker."
    capabilities = frozenset({ConnectorCapability.READ, ConnectorCapability.STREAM})
    credential_fields = ("username", "password")
    config_model = MqttConnectorConfig


class OtherConnector(PreparedConnector):
    key = "other"
    connector_type = ConnectorType.OTHER
    display_name = "Other source"
    description = "Placeholder for a tenant-specific source that needs a bespoke adapter."
    capabilities = frozenset({ConnectorCapability.READ})
    config_model = OtherConnectorConfig
