"""Connector, account and source-event contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field

from app.models.enums import ConnectorStatus, ConnectorType, WorkItemPriority
from app.schemas.common import APIModel


class ConnectorCreate(APIModel):
    name: str = Field(min_length=1, max_length=160)
    connector_type: ConnectorType
    connector_key: str | None = Field(default=None, max_length=80)
    status: ConnectorStatus = ConnectorStatus.INACTIVE
    description: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    credentials: dict[str, str] = Field(default_factory=dict, repr=False)
    webhook_secret: str | None = Field(default=None, min_length=16, max_length=512, repr=False)
    webhook_enabled: bool | None = None
    credentials_ref: str | None = Field(default=None, max_length=255)
    is_active: bool = True
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class ConnectorUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    config: dict[str, Any] | None = None
    credentials: dict[str, str] | None = Field(default=None, repr=False)
    webhook_secret: str | None = Field(default=None, min_length=16, max_length=512, repr=False)
    webhook_enabled: bool | None = None
    is_active: bool | None = None
    metadata_json: dict[str, Any] | None = None


class ConnectorRead(APIModel):
    id: str
    organization_id: str
    name: str
    connector_type: ConnectorType
    status: ConnectorStatus
    description: str | None = None
    config: dict[str, Any]
    last_synced_at: datetime | None = None
    last_health_check_at: datetime | None = None
    last_error: str | None = None
    last_error_at: datetime | None = None
    consecutive_failures: int = 0
    has_credentials: bool = False
    has_webhook_secret: bool = False
    webhook_enabled: bool = False
    webhook_path: str | None = None
    is_active: bool
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class ConnectedAccountCreate(APIModel):
    connector_id: str
    external_account_id: str = Field(min_length=1, max_length=255)
    display_name: str = Field(min_length=1, max_length=160)
    account_type: str | None = Field(default=None, max_length=80)
    status: ConnectorStatus = ConnectorStatus.ACTIVE
    scopes: list[str] = Field(default_factory=list)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class ConnectedAccountRead(APIModel):
    id: str
    organization_id: str
    connector_id: str
    external_account_id: str
    display_name: str
    account_type: str | None = None
    status: ConnectorStatus
    scopes: list[str]
    last_synced_at: datetime | None = None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class SourceEventCreate(APIModel):
    source: str = Field(min_length=1, max_length=80)
    source_record_id: str = Field(min_length=1, max_length=255)
    event_type: str = Field(min_length=1, max_length=80)
    occurred_at: datetime
    payload: dict[str, Any] = Field(default_factory=dict)
    connector_id: str | None = None
    connected_account_id: str | None = None
    checksum: str | None = Field(default=None, max_length=64)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class SourceEventRead(APIModel):
    id: str
    organization_id: str
    connector_id: str | None = None
    connected_account_id: str | None = None
    source: str
    source_record_id: str
    event_type: str
    occurred_at: datetime
    payload: dict[str, Any]
    checksum: str | None = None
    processed_at: datetime | None = None
    error_message: str | None = None
    metadata_json: dict[str, Any]
    created_at: datetime


class SourceEventWorkItemCreate(APIModel):
    title: str | None = Field(default=None, max_length=255)
    description: str | None = None
    sender_name: str | None = Field(default=None, max_length=160)
    sender_email: str | None = Field(default=None, max_length=255)
    priority: WorkItemPriority = WorkItemPriority.NORMAL
    category: str | None = Field(default=None, max_length=80)
    due_at: datetime | None = None
    assigned_employee_id: str | None = None
