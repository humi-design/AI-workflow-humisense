"""Connector platform API contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field

from app.connectors.base import ConnectorCapability
from app.models.enums import (
    ConnectorDeliveryStatus,
    ConnectorHealthStatus,
    ConnectorQuarantineStatus,
    ConnectorRunStatus,
    ConnectorRunType,
    ConnectorType,
)
from app.schemas.common import APIModel


class ConnectorCatalogRead(APIModel):
    key: str
    connector_type: ConnectorType
    display_name: str
    description: str
    operational: bool
    capabilities: list[ConnectorCapability]
    credential_fields: list[str]
    supports_webhook: bool
    supports_polling: bool
    status_note: str


class ConnectorTestRead(APIModel):
    authenticated: bool
    healthy: bool
    detail: str | None = None


class ConnectorHealthRead(APIModel):
    connector_id: str
    status: ConnectorHealthStatus
    operational: bool
    detail: str | None = None
    last_run_at: datetime | None = None
    last_success_at: datetime | None = None
    consecutive_failures: int = 0
    open_quarantine: int = 0
    last_error: str | None = None
    last_error_at: datetime | None = None


class ConnectorRunRead(APIModel):
    id: str
    organization_id: str
    connector_id: str
    run_type: ConnectorRunType
    status: ConnectorRunStatus
    started_at: datetime
    completed_at: datetime | None = None
    records_received: int
    records_valid: int
    records_ingested: int
    records_duplicate: int
    records_quarantined: int
    records_failed: int
    cursor_before: str | None = None
    cursor_after: str | None = None
    error_message: str | None = None
    metadata_json: dict[str, Any]
    created_at: datetime


class ConnectorDeliveryRead(APIModel):
    id: str
    organization_id: str
    connector_id: str
    run_id: str | None = None
    source: str
    source_record_id: str
    event_type: str
    checksum: str | None = None
    status: ConnectorDeliveryStatus
    attempts: int
    last_error: str | None = None
    next_retry_at: datetime | None = None
    source_event_id: str | None = None
    processed_at: datetime | None = None
    created_at: datetime


class ConnectorQuarantineRead(APIModel):
    id: str
    organization_id: str
    connector_id: str
    delivery_id: str
    run_id: str | None = None
    error_code: str
    error_message: str
    payload: dict[str, Any]
    attempts: int
    status: ConnectorQuarantineStatus
    resolved_at: datetime | None = None
    resolution_note: str | None = None
    created_at: datetime


class ConnectorIngestResult(APIModel):
    run_id: str
    connector_id: str
    status: ConnectorRunStatus
    records_received: int
    records_valid: int
    records_ingested: int
    records_duplicate: int
    records_quarantined: int
    records_failed: int


class WebhookAccepted(APIModel):
    status: str = "accepted"
    run_id: str | None = None
    records_received: int = 0
    records_ingested: int = 0
    records_duplicate: int = 0
    records_quarantined: int = 0
    records_failed: int = 0


class WebhookSecretUpdate(APIModel):
    webhook_secret: str = Field(min_length=16, max_length=512, repr=False)


class ConnectorQuarantineResolve(APIModel):
    note: str | None = Field(default=None, max_length=500)
