"""Canary Labs integration API contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field, model_validator

from app.schemas.common import APIModel


class CanaryConnectionCreate(APIModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    base_url: str | None = Field(default=None, max_length=500)
    historian_host: str | None = Field(default=None, max_length=255)
    historian_port: int | None = Field(default=None, ge=1, le=65535)
    site_id: str | None = Field(default=None, max_length=255)
    view: str | None = Field(default=None, max_length=255)
    path: str = Field(default="", max_length=1000)
    auth_method: Literal["anonymous", "windows", "access_token"] = "access_token"
    access_token: str | None = Field(default=None, max_length=4096, repr=False)
    username: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, max_length=1024, repr=False)
    tls_verify: bool = True
    tls_ca_cert_path: str | None = Field(default=None, max_length=500)
    historical_window_hours: int = Field(default=24, ge=1, le=8760)
    live_enabled: bool = False
    sync_enabled: bool = True
    simulation: bool = False
    simulation_scenario: Literal[
        "normal", "drift", "missing", "poor_quality", "outlier", "mixed"
    ] = "mixed"

    @model_validator(mode="after")
    def _validate_connection(self) -> CanaryConnectionCreate:
        if not self.base_url and not self.historian_host and not self.simulation:
            raise ValueError("base_url or historian_host is required")
        if self.auth_method == "access_token" and not self.access_token and not self.simulation:
            raise ValueError("access_token is required for access-token authentication")
        if self.auth_method == "windows" and not (self.username and self.password):
            raise ValueError("username and password are required for Windows authentication")
        return self


class CanarySyncSettings(APIModel):
    enabled: bool | None = None
    live_enabled: bool | None = None
    historical_window_hours: int | None = Field(default=None, ge=1, le=8760)
    live_interval_seconds: int | None = Field(default=None, ge=5, le=3600)


class CanaryTagMappingUpdate(APIModel):
    machine_id: str | None = None
    production_line_id: str | None = None
    monitoring_enabled: bool | None = None
    expected_interval_seconds: int | None = Field(default=None, ge=1, le=86400)
    delayed_after_seconds: int | None = Field(default=None, ge=1, le=604800)
    stale_after_seconds: int | None = Field(default=None, ge=1, le=2592000)


class CanaryTagSelection(APIModel):
    source_tag_ids: list[str] = Field(min_length=1, max_length=5000)
    selected: bool = True
    monitoring_enabled: bool | None = None


class CanaryTagRead(APIModel):
    id: str
    organization_id: str
    connector_id: str
    source_tag_id: str
    name: str
    path: str | None = None
    description: str | None = None
    data_type: str | None = None
    engineering_unit: str | None = None
    asset_type: str | None = None
    asset_instance: str | None = None
    properties: dict[str, Any]
    machine_id: str | None = None
    production_line_id: str | None = None
    mapping_source: str | None = None
    is_selected: bool
    monitoring_enabled: bool
    expected_interval_seconds: int | None = None
    delayed_after_seconds: int | None = None
    stale_after_seconds: int | None = None
    last_source_at: datetime | None = None
    last_ingested_at: datetime | None = None
    last_quality_code: int | None = None
    last_quality_description: str | None = None
    last_quality_category: str | None = None
    last_freshness: str | None = None
    created_at: datetime
    updated_at: datetime


class CanaryAssetRead(APIModel):
    id: str
    view_name: str
    asset_type: str
    parent_type: str | None = None
    instance_path: str
    tags: list[str]
    machine_id: str | None = None
    production_line_id: str | None = None
    metadata_json: dict[str, Any]


class CanarySyncStateRead(APIModel):
    enabled: bool
    live_enabled: bool
    paused: bool
    status: str
    historical_window_hours: int
    live_interval_seconds: int
    checkpoint: dict[str, Any]
    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    last_error: str | None = None
    last_error_at: datetime | None = None
    last_run_id: str | None = None


class CanaryHealthRead(APIModel):
    connector_id: str
    status: str
    authenticated: bool
    views_reachable: bool
    licensed: bool
    latency_ms: float | None = None
    error_category: str | None = None
    detail: str | None = None
    checked_at: datetime | None = None
    simulated: bool = False


class CanaryConnectionSummary(APIModel):
    id: str
    name: str
    description: str | None = None
    status: str
    is_active: bool
    simulated: bool
    site_id: str | None = None
    view: str | None = None
    tag_count: int
    selected_tag_count: int
    monitored_tag_count: int
    last_sync_at: datetime | None = None
    last_error: str | None = None
    health: CanaryHealthRead | None = None
    sync_state: CanarySyncStateRead | None = None


class CanaryConnectionRead(CanaryConnectionSummary):
    config: dict[str, Any]
    has_credentials: bool


class CanaryOverviewRead(APIModel):
    connections: list[CanaryConnectionSummary]
    total_tags: int
    selected_tags: int
    monitored_tags: int
    live_tags: int
    delayed_tags: int
    stale_tags: int
    missing_tags: int
    bad_quality_tags: int
    last_sync_at: datetime | None = None
    warnings: list[str] = Field(default_factory=list)


class CanaryDiscoveryRead(APIModel):
    views: list[str]
    nodes: dict[str, Any]
    tags: list[str]
    properties: dict[str, Any]
    assets: list[CanaryAssetRead] = Field(default_factory=list)
    continuation: list[str] = Field(default_factory=list)
    simulated: bool = False


class CanaryNodeRead(APIModel):
    nodes: dict[str, Any]


class CanaryTagPage(APIModel):
    items: list[CanaryTagRead]
    total: int
    limit: int
    offset: int


class CanaryPointRead(APIModel):
    timestamp: datetime
    timestamp_text: str
    value: Any = None
    quality_code: int | None = None
    quality_description: str | None = None
    quality_category: str | None = None


class CanaryDataQuery(APIModel):
    tags: list[str] = Field(min_length=1, max_length=100)
    start_time: str | None = Field(default=None, max_length=80)
    end_time: str | None = Field(default=None, max_length=80)
    aggregate_name: str | None = Field(default=None, max_length=80)
    aggregate_interval: str | None = Field(default=None, max_length=40)
    include_quality: bool = True
    include_bounds: bool = False
    max_size: int = Field(default=2000, ge=1, le=100_000)
    use_tag_data2: bool = False


class CanaryDataRead(APIModel):
    data: dict[str, list[CanaryPointRead]]
    continuation: list[str] = Field(default_factory=list)
    simulated: bool = False
    aggregate_name: str | None = None
    aggregate_interval: str | None = None


class CanaryLatestRead(APIModel):
    tags: list[str] = Field(min_length=1, max_length=500)
    data: dict[str, list[CanaryPointRead]]
    simulated: bool = False


class CanaryLiveStart(APIModel):
    tags: list[str] | None = Field(default=None, max_length=500)
    mode: Literal["AllValues", "LastValue"] = "AllValues"
    include_quality: bool = True


class CanaryLiveRead(APIModel):
    tags: list[str]
    data: dict[str, list[CanaryPointRead]]
    continuation: list[str] = Field(default_factory=list)
    expires_at: datetime | None = None
    simulated: bool = False


class CanaryPropertiesRead(APIModel):
    properties: dict[str, Any]


class CanaryQualityRead(APIModel):
    qualities: dict[int, str]


class CanaryAggregatesRead(APIModel):
    aggregates: dict[str, str]


class CanaryTestRead(APIModel):
    authenticated: bool
    views_reachable: bool
    licensed: bool
    latency_ms: float | None = None
    auth_method: str
    endpoint: str
    detail: str | None = None
    error_category: str | None = None
    simulated: bool = False


class CanaryMappingHistoryRead(APIModel):
    id: str
    canary_tag_id: str
    previous_machine_id: str | None = None
    new_machine_id: str | None = None
    previous_line_id: str | None = None
    new_line_id: str | None = None
    source: str
    actor_user_id: str | None = None
    created_at: datetime


class CanarySyncRead(APIModel):
    run_id: str
    connector_id: str
    status: str
    records_received: int
    records_ingested: int
    records_duplicate: int
    records_missing: int
    records_bad_quality: int
    tags_synced: int
    window_start: datetime | None = None
    window_end: datetime | None = None
    simulated: bool = False
    error: str | None = None


class CanaryLatestQuery(APIModel):
    tags: list[str] = Field(min_length=1, max_length=500)


class CanarySelectionRead(APIModel):
    updated: int


class CanaryAutoMapRead(APIModel):
    mapped: int
    skipped: int
