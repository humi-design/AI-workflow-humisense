"""Provider-independent connector framework.

CSV and generic signed webhooks are operational. Email, Teams, Slack, WhatsApp
Business, Canary Labs, ERP, CRM, custom manufacturing and REST interfaces are
prepared but not yet operational.
"""

from app.connectors.base import (
    AuthResult,
    ConnectorCapability,
    ConnectorContext,
    ConnectorDefinition,
    ConnectorInfo,
    ConnectorRegistry,
    FetchResult,
    HealthResult,
    NormalizedRecord,
    RawRecord,
    SyncResult,
    ValidationResult,
    build_context,
)
from app.connectors.bootstrap import build_connector_registry

__all__ = [
    "AuthResult",
    "ConnectorCapability",
    "ConnectorContext",
    "ConnectorDefinition",
    "ConnectorInfo",
    "ConnectorRegistry",
    "FetchResult",
    "HealthResult",
    "NormalizedRecord",
    "RawRecord",
    "SyncResult",
    "ValidationResult",
    "build_connector_registry",
    "build_context",
]
