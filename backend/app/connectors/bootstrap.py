"""Build the process-wide connector registry."""

from __future__ import annotations

from app.connectors.base import ConnectorRegistry
from app.connectors.canary_connector import CanaryConnector
from app.connectors.csv_connector import CsvConnector
from app.connectors.prepared import (
    CrmConnector,
    CustomManufacturingConnector,
    EmailConnector,
    ErpConnector,
    MqttConnector,
    OpcUaConnector,
    OtherConnector,
    SlackConnector,
    TeamsConnector,
    WhatsAppConnector,
)
from app.connectors.rest_connector import RestConnector
from app.connectors.webhook_connector import WebhookConnector


def build_connector_registry() -> ConnectorRegistry:
    registry = ConnectorRegistry()
    for definition in (
        CsvConnector(),
        WebhookConnector(),
        EmailConnector(),
        TeamsConnector(),
        SlackConnector(),
        WhatsAppConnector(),
        CanaryConnector(),
        ErpConnector(),
        CrmConnector(),
        CustomManufacturingConnector(),
        OpcUaConnector(),
        MqttConnector(),
        OtherConnector(),
        RestConnector(),
    ):
        registry.register(definition)
    return registry
