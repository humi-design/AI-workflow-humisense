"""Canary historian discovery, synchronization and live-data service.

All operations are organization-scoped. The service never accepts an
organization or tenant id from request data; callers pass the authenticated
principal's organization id.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base import ConnectorContext, ConnectorRegistry
from app.connectors.bootstrap import build_connector_registry
from app.connectors.canary_connector import (
    CanaryApiError,
    CanaryConnector,
    CanaryPoint,
    CanaryTagDataBatch,
    normalize_quality,
)
from app.connectors.config import CanaryConnectorConfig, CanarySimulatedConnectorConfig
from app.core.config import Settings, get_settings
from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.models.base import new_uuid
from app.models.canary import (
    CanaryAsset,
    CanaryHealthRecord,
    CanaryLiveSession,
    CanarySyncState,
    CanaryTag,
)
from app.models.enums import (
    ActorType,
    ConnectorRunStatus,
    ConnectorRunType,
    ConnectorStatus,
    ConnectorType,
    ReadingQuality,
    TagDataType,
)
from app.models.industrial import IndustrialTag, SensorReading
from app.models.integration import Connector
from app.repositories.base import utcnow
from app.repositories.canary import (
    CanaryAssetRepository,
    CanaryHealthRecordRepository,
    CanaryLiveSessionRepository,
    CanaryMappingEventRepository,
    CanarySyncStateRepository,
    CanaryTagRepository,
    freshness_state,
)
from app.repositories.industrial import (
    IndustrialTagRepository,
    MachineRepository,
    ProductionLineRepository,
    SensorReadingRepository,
)
from app.repositories.ingestion import ConnectorRunRepository
from app.repositories.integration import ConnectorRepository
from app.schemas.canary import (
    CanaryAggregatesRead,
    CanaryAssetRead,
    CanaryConnectionCreate,
    CanaryConnectionRead,
    CanaryConnectionSummary,
    CanaryDataQuery,
    CanaryDataRead,
    CanaryDiscoveryRead,
    CanaryHealthRead,
    CanaryLatestRead,
    CanaryLiveRead,
    CanaryLiveStart,
    CanaryMappingHistoryRead,
    CanaryNodeRead,
    CanaryOverviewRead,
    CanaryPointRead,
    CanaryPropertiesRead,
    CanaryQualityRead,
    CanarySyncRead,
    CanarySyncSettings,
    CanarySyncStateRead,
    CanaryTagMappingUpdate,
    CanaryTagPage,
    CanaryTagRead,
    CanaryTagSelection,
    CanaryTestRead,
)
from app.schemas.integration import ConnectorCreate
from app.security.credentials import CredentialCipher
from app.services.connectors import ConnectorService
from app.services.operations import AuditService

logger = logging.getLogger(__name__)


class CanaryService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        registry: ConnectorRegistry | None = None,
    ) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.registry = registry or build_connector_registry()
        self.connectors = ConnectorService(session, settings=self.settings, registry=self.registry)
        self.connector_repo = ConnectorRepository(session)
        self.tags = CanaryTagRepository(session)
        self.assets = CanaryAssetRepository(session)
        self.states = CanarySyncStateRepository(session)
        self.health_records = CanaryHealthRecordRepository(session)
        self.live_sessions = CanaryLiveSessionRepository(session)
        self.mapping_events = CanaryMappingEventRepository(session)
        self.industrial_tags = IndustrialTagRepository(session)
        self.readings = SensorReadingRepository(session)
        self.machines = MachineRepository(session)
        self.lines = ProductionLineRepository(session)
        self.runs = ConnectorRunRepository(session)
        self.audit = AuditService(session)
        self.cipher = CredentialCipher.from_settings(self.settings)

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------
    async def create_connection(
        self,
        *,
        organization_id: str,
        payload: CanaryConnectionCreate,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> CanaryConnectionRead:
        key = "canary_simulated" if payload.simulation else "canary"
        if payload.simulation and self.settings.is_production:
            raise BadRequestError("The simulated Canary adapter is disabled in production.")
        config: dict[str, Any] = {
            "base_url": payload.base_url,
            "historian_host": payload.historian_host,
            "historian_port": payload.historian_port,
            "site_id": payload.site_id,
            "view": payload.view,
            "path": payload.path,
            "auth_method": "anonymous" if payload.simulation else payload.auth_method,
            "tls_verify": payload.tls_verify,
            "tls_ca_cert_path": payload.tls_ca_cert_path,
            "historical_window_hours": payload.historical_window_hours,
            "live_mode": "AllValues",
            "include_quality": True,
            "max_size": 5000,
            "max_tags": 5000,
            "max_batches": 20,
            "tags": [],
        }
        if payload.simulation:
            config.update(
                {
                    "scenario": payload.simulation_scenario,
                    "seed": 42,
                    "history_hours": min(payload.historical_window_hours, 720),
                    "sample_interval_seconds": 60,
                }
            )
        credentials: dict[str, str] = {}
        if payload.auth_method == "access_token" and payload.access_token:
            credentials["access_token"] = payload.access_token
        if payload.auth_method == "windows":
            if payload.username:
                credentials["username"] = payload.username
            if payload.password:
                credentials["password"] = payload.password
        connector = await self.connectors.create_connector(
            organization_id=organization_id,
            payload=ConnectorCreate(
                name=payload.name,
                connector_type=ConnectorType.CANARY,
                connector_key=key,
                description=payload.description,
                config=config,
                credentials=credentials,
                is_active=True,
                metadata_json={"connector_key": key, "simulated": payload.simulation},
            ),
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
        await self.states.add(
            CanarySyncState(
                organization_id=organization_id,
                connector_id=connector.id,
                enabled=payload.sync_enabled,
                live_enabled=payload.live_enabled,
                historical_window_hours=payload.historical_window_hours,
                live_interval_seconds=15,
                checkpoint={},
                metadata_json={"simulated": payload.simulation},
            )
        )
        if payload.simulation:
            connector = await self.connectors.connect(
                organization_id=organization_id,
                connector_id=connector.id,
                actor_user_id=actor_user_id,
                request_id=request_id,
            )
        await self.audit.record(
            organization_id=organization_id,
            action="canary.connection.created",
            entity_type="connector",
            entity_id=connector.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            after={
                "name": connector.name,
                "simulated": payload.simulation,
                "auth_method": config["auth_method"],
                "site_id": payload.site_id,
            },
            request_id=request_id,
        )
        return await self.get_connection(organization_id=organization_id, connector_id=connector.id)

    async def list_connections(
        self, *, organization_id: str, limit: int = 100, offset: int = 0
    ) -> list[CanaryConnectionSummary]:
        connectors = await self.connector_repo.list_by_type(
            organization_id=organization_id,
            connector_type=ConnectorType.CANARY,
            limit=limit,
            offset=offset,
        )
        return [await self._summary(connector) for connector in connectors]

    async def get_connection(
        self, *, organization_id: str, connector_id: str
    ) -> CanaryConnectionRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        summary = await self._summary(connector)
        return CanaryConnectionRead(
            **summary.model_dump(),
            config=connector.config,
            has_credentials=connector.has_credentials,
        )

    async def _connector(self, *, organization_id: str, connector_id: str) -> Connector:
        connector = await self.connectors.get_connector(
            organization_id=organization_id, connector_id=connector_id
        )
        if connector.connector_type is not ConnectorType.CANARY:
            raise NotFoundError("The Canary connection was not found.")
        return connector

    def _is_simulated(self, connector: Connector) -> bool:
        return str((connector.metadata_json or {}).get("connector_key") or "") == "canary_simulated"

    def _adapter(self, connector: Connector) -> CanaryConnector:
        definition = self.connectors.definition_for(connector)
        if not isinstance(definition, CanaryConnector):
            raise BadRequestError("The connection is not a Canary adapter.")
        return definition

    def _config(self, connector: Connector) -> CanaryConnectorConfig:
        if self._is_simulated(connector):
            return CanarySimulatedConnectorConfig.model_validate(connector.config)
        return CanaryConnectorConfig.model_validate(connector.config)

    def _context(self, connector: Connector) -> ConnectorContext:
        return self.connectors.build_context(connector)

    async def _state(self, connector: Connector) -> CanarySyncState:
        state = await self.states.get_for_connector(
            organization_id=connector.organization_id, connector_id=connector.id
        )
        if state is None:
            state = await self.states.add(
                CanarySyncState(
                    organization_id=connector.organization_id,
                    connector_id=connector.id,
                    historical_window_hours=self._config(connector).historical_window_hours,
                    live_interval_seconds=self._config(connector).live_interval_seconds,
                    checkpoint={},
                    metadata_json={"simulated": self._is_simulated(connector)},
                )
            )
        return state

    async def _summary(self, connector: Connector) -> CanaryConnectionSummary:
        config = self._config(connector)
        state = await self._state(connector)
        tag_count = await self.tags.count_for_connector(
            organization_id=connector.organization_id, connector_id=connector.id
        )
        selected = await self.tags.count_for_connector(
            organization_id=connector.organization_id,
            connector_id=connector.id,
            selected=True,
        )
        monitored = await self.tags.list_monitored(
            organization_id=connector.organization_id, connector_id=connector.id
        )
        health = await self.health(
            organization_id=connector.organization_id, connector_id=connector.id
        )
        return CanaryConnectionSummary(
            id=connector.id,
            name=connector.name,
            description=connector.description,
            status=health.status if health.checked_at else connector.status.value,
            is_active=connector.is_active,
            simulated=self._is_simulated(connector),
            site_id=config.site_id,
            view=config.view,
            tag_count=tag_count,
            selected_tag_count=selected,
            monitored_tag_count=len(monitored),
            last_sync_at=connector.last_synced_at or state.last_success_at,
            last_error=connector.last_error or state.last_error,
            health=health,
            sync_state=CanarySyncStateRead.model_validate(state),
        )

    async def overview(self, *, organization_id: str) -> CanaryOverviewRead:
        connections = await self.list_connections(organization_id=organization_id)
        tags: list[CanaryTag] = []
        for connection in connections:
            tags.extend(
                await self.tags.list_for_connector(
                    organization_id=organization_id,
                    connector_id=connection.id,
                    limit=10_000,
                )
            )
        now = utcnow()
        counts = {"LIVE": 0, "DELAYED": 0, "STALE": 0, "MISSING": 0}
        bad_quality = 0
        for tag in tags:
            state = self._tag_freshness(tag, self._default_thresholds(tag), now)
            tag.last_freshness = state
            counts[state] = counts.get(state, 0) + 1
            if tag.last_quality_category in {"BAD", "UNCERTAIN", "UNKNOWN"}:
                bad_quality += 1
        warnings: list[str] = []
        simulated = [item for item in connections if item.simulated]
        if simulated:
            warnings.append(
                f"{len(simulated)} connection(s) use the simulated adapter. "
                "Their readings are labelled SIMULATED."
            )
        if any(
            item.status in {"auth_failed", "unlicensed", "unreachable", "error"}
            for item in connections
        ):
            warnings.append(
                "One or more Canary connections have an authentication, license or "
                "reachability problem."
            )
        if counts["STALE"] or counts["MISSING"]:
            warnings.append(
                f"{counts['STALE']} tag(s) are stale and {counts['MISSING']} have "
                "no source timestamp."
            )
        if tags and not any(tag.is_selected for tag in tags):
            warnings.append("Tags were discovered but none are selected for monitoring.")
        if not connections:
            warnings.append("No Canary connection is configured.")
        return CanaryOverviewRead(
            connections=connections,
            total_tags=len(tags),
            selected_tags=sum(1 for tag in tags if tag.is_selected),
            monitored_tags=sum(1 for tag in tags if tag.monitoring_enabled),
            live_tags=counts["LIVE"],
            delayed_tags=counts["DELAYED"],
            stale_tags=counts["STALE"],
            missing_tags=counts["MISSING"],
            bad_quality_tags=bad_quality,
            last_sync_at=max(
                (item.last_sync_at for item in connections if item.last_sync_at),
                default=None,
            ),
            warnings=warnings,
        )

    # ------------------------------------------------------------------
    # Health and testing
    # ------------------------------------------------------------------
    async def test_connection(
        self,
        *,
        organization_id: str,
        connector_id: str,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> CanaryTestRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        adapter = self._adapter(connector)
        report = await adapter.test_connection(self._context(connector))
        status = self._health_status(report)
        checked_at = utcnow()
        await self.health_records.add(
            CanaryHealthRecord(
                organization_id=organization_id,
                connector_id=connector.id,
                status=status,
                authenticated=bool(report.get("authenticated")),
                views_reachable=bool(report.get("views_reachable")),
                licensed=bool(report.get("licensed")),
                latency_ms=report.get("latency_ms"),
                error_category=report.get("error_category"),
                detail=str(report.get("detail") or "")[:2000] or None,
                checked_at=checked_at,
                metadata_json={"simulated": self._is_simulated(connector)},
            )
        )
        connector.last_health_check_at = checked_at
        if status == "healthy":
            connector.status = ConnectorStatus.ACTIVE
            connector.last_error = None
            connector.last_error_at = None
            connector.consecutive_failures = 0
        else:
            connector.status = ConnectorStatus.ERROR
            connector.last_error = str(report.get("detail") or "Canary connection test failed.")[
                :2000
            ]
            connector.last_error_at = checked_at
            connector.consecutive_failures += 1
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="canary.connection.tested",
            entity_type="connector",
            entity_id=connector.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            after={"status": status, "simulated": self._is_simulated(connector)},
            request_id=request_id,
        )
        return CanaryTestRead(
            authenticated=bool(report.get("authenticated")),
            views_reachable=bool(report.get("views_reachable")),
            licensed=bool(report.get("licensed")),
            latency_ms=report.get("latency_ms"),
            auth_method=str(report.get("auth_method") or "unknown"),
            endpoint=str(report.get("endpoint") or ""),
            detail=report.get("detail"),
            error_category=report.get("error_category"),
            simulated=self._is_simulated(connector),
        )

    async def health(self, *, organization_id: str, connector_id: str) -> CanaryHealthRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        record = await self.health_records.latest(
            organization_id=organization_id, connector_id=connector_id
        )
        if record is None:
            return CanaryHealthRead(
                connector_id=connector_id,
                status="unknown",
                authenticated=False,
                views_reachable=False,
                licensed=False,
                detail="No connection test has completed yet.",
                simulated=self._is_simulated(connector),
            )
        return CanaryHealthRead(
            connector_id=connector_id,
            status=record.status,
            authenticated=record.authenticated,
            views_reachable=record.views_reachable,
            licensed=record.licensed,
            latency_ms=record.latency_ms,
            error_category=record.error_category,
            detail=record.detail,
            checked_at=record.checked_at,
            simulated=self._is_simulated(connector),
        )

    async def health_history(
        self, *, organization_id: str, connector_id: str, limit: int = 50
    ) -> list[CanaryHealthRead]:
        await self._connector(organization_id=organization_id, connector_id=connector_id)
        records = await self.health_records.list_recent(
            organization_id=organization_id, connector_id=connector_id, limit=limit
        )
        return [
            CanaryHealthRead(
                connector_id=connector_id,
                status=record.status,
                authenticated=record.authenticated,
                views_reachable=record.views_reachable,
                licensed=record.licensed,
                latency_ms=record.latency_ms,
                error_category=record.error_category,
                detail=record.detail,
                checked_at=record.checked_at,
            )
            for record in records
        ]

    @staticmethod
    def _health_status(report: dict[str, Any]) -> str:
        if not report.get("authenticated"):
            if report.get("error_category") == "authentication":
                return "auth_failed"
            return (
                "unreachable" if report.get("error_category") in {"network", "request"} else "error"
            )
        if not report.get("views_reachable"):
            return "unreachable"
        if not report.get("licensed"):
            return "unlicensed"
        return "healthy"

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    async def browse_nodes(
        self, *, organization_id: str, connector_id: str, path: str = ""
    ) -> CanaryNodeRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        return CanaryNodeRead(
            nodes=await self._adapter(connector).browse_nodes(self._context(connector), path)
        )

    async def discover(
        self,
        *,
        organization_id: str,
        connector_id: str,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> CanaryDiscoveryRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        adapter = self._adapter(connector)
        context = self._context(connector)
        config = self._config(connector)
        result = await adapter.discover(context, view=config.view)
        properties: dict[str, Any] = {}
        if result.tags:
            properties = await adapter.get_tag_properties(context, result.tags[:5000])
        now = utcnow()
        for tag in result.tags:
            prop = properties.get(tag) or {}
            existing = await self.tags.get_by_source(
                organization_id=organization_id,
                connector_id=connector.id,
                source_tag_id=tag,
            )
            asset_instance = self._string_property(prop, "assetInstance", "asset_instance")
            asset_type = self._string_property(prop, "assetType", "asset_type")
            unit = self._string_property(prop, "units", "unit", "engineeringUnit")
            data_type = self._string_property(prop, "dataType", "data_type") or "numeric"
            values = {
                "name": self._string_property(prop, "description", "name")
                or tag.rsplit(".", 1)[-1],
                "path": tag.rsplit(".", 1)[0] if "." in tag else None,
                "description": self._string_property(prop, "description", "name"),
                "data_type": data_type,
                "engineering_unit": unit,
                "asset_type": asset_type,
                "asset_instance": asset_instance,
                "properties": prop,
                "last_discovered_at": now,
            }
            if existing is None:
                await self.tags.add(
                    CanaryTag(
                        organization_id=organization_id,
                        connector_id=connector.id,
                        source_tag_id=tag,
                        is_selected=False,
                        monitoring_enabled=False,
                        metadata_json={"simulated": self._is_simulated(connector)},
                        **values,
                    )
                )
            else:
                await self.tags.update(existing, values)
        asset_records = await self._discover_assets(
            connector=connector,
            adapter=adapter,
            context=context,
            views=result.views,
            selected_view=config.view,
        )
        await self.audit.record(
            organization_id=organization_id,
            action="canary.discovery.completed",
            entity_type="connector",
            entity_id=connector.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            after={
                "views": len(result.views),
                "tags": len(result.tags),
                "assets": len(asset_records),
            },
            request_id=request_id,
        )
        return CanaryDiscoveryRead(
            views=result.views,
            nodes=result.nodes,
            tags=result.tags,
            properties=properties,
            assets=[CanaryAssetRead.model_validate(item) for item in asset_records],
            continuation=result.continuation,
            simulated=self._is_simulated(connector),
        )

    async def _discover_assets(
        self,
        *,
        connector: Connector,
        adapter: CanaryConnector,
        context: ConnectorContext,
        views: list[str],
        selected_view: str | None,
    ) -> list[CanaryAsset]:
        records: list[CanaryAsset] = []
        view_names = [selected_view] if selected_view else views[:10]
        for view in view_names:
            if not view:
                continue
            asset_types = await adapter.get_asset_types(context, view=view)
            for asset_type in asset_types[:100]:
                tags = await adapter.get_asset_type_tags(context, view=view, asset_type=asset_type)
                instances = await adapter.get_asset_instances(
                    context, view=view, asset_type=asset_type
                )
                for instance in instances[:500]:
                    existing = await self.assets.get_by_instance(
                        organization_id=connector.organization_id,
                        connector_id=connector.id,
                        view_name=view,
                        asset_type=asset_type,
                        instance_path=instance,
                    )
                    if existing is None:
                        existing = await self.assets.add(
                            CanaryAsset(
                                organization_id=connector.organization_id,
                                connector_id=connector.id,
                                view_name=view,
                                asset_type=asset_type,
                                instance_path=instance,
                                tags=tags,
                                metadata_json={"simulated": self._is_simulated(connector)},
                            )
                        )
                    else:
                        await self.assets.update(existing, {"tags": tags})
                    records.append(existing)
        return records

    async def list_assets(
        self, *, organization_id: str, connector_id: str
    ) -> list[CanaryAssetRead]:
        await self._connector(organization_id=organization_id, connector_id=connector_id)
        records = await self.assets.list_for_connector(
            organization_id=organization_id, connector_id=connector_id
        )
        return [CanaryAssetRead.model_validate(item) for item in records]

    async def get_properties(
        self, *, organization_id: str, connector_id: str, tags: list[str]
    ) -> CanaryPropertiesRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        return CanaryPropertiesRead(
            properties=await self._adapter(connector).get_tag_properties(
                self._context(connector), tags[:5000]
            )
        )

    async def get_qualities(
        self, *, organization_id: str, connector_id: str, codes: list[int]
    ) -> CanaryQualityRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        labels = await self._adapter(connector).get_qualities(self._context(connector), codes[:500])
        return CanaryQualityRead(qualities=labels)

    async def get_aggregates(
        self, *, organization_id: str, connector_id: str
    ) -> CanaryAggregatesRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        return CanaryAggregatesRead(
            aggregates=await self._adapter(connector).get_aggregates(self._context(connector))
        )

    # ------------------------------------------------------------------
    # Tags and mapping
    # ------------------------------------------------------------------
    async def list_tags(
        self,
        *,
        organization_id: str,
        connector_id: str,
        selected: bool | None = None,
        search: str | None = None,
        machine_id: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> CanaryTagPage:
        await self._connector(organization_id=organization_id, connector_id=connector_id)
        records = await self.tags.list_for_connector(
            organization_id=organization_id,
            connector_id=connector_id,
            selected=selected,
            search=search,
            machine_id=machine_id,
            limit=limit,
            offset=offset,
        )
        total = await self.tags.count_for_connector(
            organization_id=organization_id,
            connector_id=connector_id,
            selected=selected,
            search=search,
            machine_id=machine_id,
        )
        now = utcnow()
        items = [
            CanaryTagRead.model_validate(tag).model_copy(
                update={
                    "last_freshness": self._tag_freshness(tag, self._default_thresholds(tag), now)
                }
            )
            for tag in records
        ]
        return CanaryTagPage(items=items, total=total, limit=limit, offset=offset)

    async def select_tags(
        self,
        *,
        organization_id: str,
        connector_id: str,
        payload: CanaryTagSelection,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> int:
        await self._connector(organization_id=organization_id, connector_id=connector_id)
        updated = 0
        for source_tag_id in payload.source_tag_ids:
            tag = await self.tags.get_by_source(
                organization_id=organization_id,
                connector_id=connector_id,
                source_tag_id=source_tag_id,
            )
            if tag is None:
                continue
            values: dict[str, Any] = {"is_selected": payload.selected}
            if payload.monitoring_enabled is not None:
                values["monitoring_enabled"] = payload.monitoring_enabled
            elif payload.selected:
                values["monitoring_enabled"] = True
            else:
                values["monitoring_enabled"] = False
            await self.tags.update(tag, values)
            updated += 1
        await self.audit.record(
            organization_id=organization_id,
            action="canary.tags.selected",
            entity_type="connector",
            entity_id=connector_id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            after={"selected": payload.selected, "count": updated},
            request_id=request_id,
        )
        return updated

    async def update_mapping(
        self,
        *,
        organization_id: str,
        connector_id: str,
        tag_id: str,
        payload: CanaryTagMappingUpdate,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> CanaryTagRead:
        await self._connector(organization_id=organization_id, connector_id=connector_id)
        tag = await self.tags.get(organization_id=organization_id, entity_id=tag_id)
        if tag is None or tag.connector_id != connector_id:
            raise NotFoundError("The Canary tag was not found.")
        if payload.machine_id:
            machine = await self.machines.get(
                organization_id=organization_id, entity_id=payload.machine_id
            )
            if machine is None:
                raise NotFoundError("The machine was not found.")
            if payload.production_line_id is None:
                payload.production_line_id = machine.production_line_id
        if payload.production_line_id:
            line = await self.lines.get(
                organization_id=organization_id, entity_id=payload.production_line_id
            )
            if line is None:
                raise NotFoundError("The production line was not found.")
            if payload.machine_id:
                machine = await self.machines.get(
                    organization_id=organization_id, entity_id=payload.machine_id
                )
                if machine is not None and machine.production_line_id not in {
                    None,
                    payload.production_line_id,
                }:
                    raise BadRequestError(
                        "The machine does not belong to the selected production line."
                    )
        previous_machine_id = tag.machine_id
        previous_line_id = tag.production_line_id
        values = payload.model_dump(exclude_unset=True)
        if "monitoring_enabled" in values and values["monitoring_enabled"]:
            values["is_selected"] = True
        values["mapping_source"] = "manual"
        updated = await self.tags.update(tag, values)
        await self.mapping_events.create(
            organization_id=organization_id,
            connector_id=connector_id,
            canary_tag_id=tag.id,
            previous_machine_id=previous_machine_id,
            new_machine_id=updated.machine_id,
            previous_line_id=previous_line_id,
            new_line_id=updated.production_line_id,
            source="manual",
            actor_user_id=actor_user_id,
        )
        await self.audit.record(
            organization_id=organization_id,
            action="canary.tag.mapped",
            entity_type="canary_tag",
            entity_id=tag.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            before={"machine_id": previous_machine_id, "production_line_id": previous_line_id},
            after={
                "machine_id": updated.machine_id,
                "production_line_id": updated.production_line_id,
            },
            request_id=request_id,
        )
        self._refresh_tag_freshness(updated, utcnow())
        return CanaryTagRead.model_validate(updated)

    async def auto_map(
        self,
        *,
        organization_id: str,
        connector_id: str,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, int]:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        machines = await self.machines.list(organization_id=organization_id, limit=1000)
        index: dict[str, list[Any]] = {}
        for machine in machines:
            for candidate in (machine.code, machine.name):
                key = self._normalise_mapping_key(candidate)
                if key:
                    index.setdefault(key, []).append(machine)
        tags = await self.tags.list_for_connector(
            organization_id=organization_id, connector_id=connector_id, limit=10_000
        )
        mapped = 0
        skipped = 0
        for tag in tags:
            if tag.machine_id:
                skipped += 1
                continue
            candidates = [
                tag.asset_instance or "",
                tag.source_tag_id.rsplit(".", 1)[0],
            ]
            matches: list[Any] = []
            for candidate in candidates:
                for part in re.split(r"[./\\]", candidate):
                    matches = index.get(self._normalise_mapping_key(part), [])
                    if matches:
                        break
                if matches:
                    break
            if len(matches) != 1:
                skipped += 1
                continue
            machine = matches[0]
            await self.tags.update(
                tag,
                {
                    "machine_id": machine.id,
                    "production_line_id": machine.production_line_id,
                    "mapping_source": "auto",
                },
            )
            await self.mapping_events.create(
                organization_id=organization_id,
                connector_id=connector_id,
                canary_tag_id=tag.id,
                previous_machine_id=None,
                new_machine_id=machine.id,
                previous_line_id=None,
                new_line_id=machine.production_line_id,
                source="auto",
                actor_user_id=actor_user_id,
                metadata_json={"matched_code": machine.code},
            )
            mapped += 1
        await self.audit.record(
            organization_id=organization_id,
            action="canary.mapping.auto_completed",
            entity_type="connector",
            entity_id=connector.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            after={"mapped": mapped, "skipped": skipped},
            request_id=request_id,
        )
        return {"mapped": mapped, "skipped": skipped}

    async def mapping_history(
        self, *, organization_id: str, tag_id: str
    ) -> list[CanaryMappingHistoryRead]:
        tag = await self.tags.get(organization_id=organization_id, entity_id=tag_id)
        if tag is None:
            raise NotFoundError("The Canary tag was not found.")
        events = await self.mapping_events.list_for_tag(
            organization_id=organization_id, tag_id=tag_id
        )
        return [CanaryMappingHistoryRead.model_validate(item) for item in events]

    # ------------------------------------------------------------------
    # Preview and live data
    # ------------------------------------------------------------------
    async def get_data(
        self, *, organization_id: str, connector_id: str, query: CanaryDataQuery
    ) -> CanaryDataRead:
        if bool(query.aggregate_name) != bool(query.aggregate_interval):
            raise BadRequestError(
                "aggregate_name and aggregate_interval must be provided together."
            )
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        batch = await self._adapter(connector).get_tag_data(
            self._context(connector),
            query.tags,
            start_time=query.start_time,
            end_time=query.end_time,
            aggregate_name=query.aggregate_name,
            aggregate_interval=query.aggregate_interval,
            include_quality=query.include_quality,
            include_bounds=query.include_bounds,
            max_size=query.max_size,
            use_tag_data2=query.use_tag_data2,
        )
        return CanaryDataRead(
            data=self._point_map(batch),
            continuation=batch.continuation,
            simulated=self._is_simulated(connector),
            aggregate_name=query.aggregate_name,
            aggregate_interval=query.aggregate_interval,
        )

    async def get_latest(
        self, *, organization_id: str, connector_id: str, tags: list[str]
    ) -> CanaryLatestRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        batch = await self._adapter(connector).get_latest(self._context(connector), tags)
        return CanaryLatestRead(
            tags=tags,
            data=self._point_map(batch),
            simulated=self._is_simulated(connector),
        )

    async def start_live(
        self,
        *,
        organization_id: str,
        connector_id: str,
        payload: CanaryLiveStart,
    ) -> CanaryLiveRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        selected = await self.tags.list_monitored(
            organization_id=organization_id, connector_id=connector_id
        )
        tags = payload.tags or [tag.source_tag_id for tag in selected]
        if not tags:
            raise BadRequestError(
                "Select and monitor at least one Canary tag before starting live data."
            )
        token = await self._adapter(connector).get_live_data_token(
            self._context(connector),
            tags,
            mode=payload.mode,
            include_quality=payload.include_quality,
        )
        state = await self._state(connector)
        await self.states.update(state, {"live_enabled": True})
        expires_at = utcnow() + timedelta(minutes=4)
        existing = await self.live_sessions.get_for_connector(
            organization_id=organization_id, connector_id=connector_id
        )
        encrypted = self.cipher.encrypt_text(token)
        if existing is None:
            await self.live_sessions.add(
                CanaryLiveSession(
                    organization_id=organization_id,
                    connector_id=connector_id,
                    tags=tags,
                    mode=payload.mode,
                    token_encrypted=encrypted,
                    continuation=[],
                    last_used_at=utcnow(),
                    expires_at=expires_at,
                )
            )
        else:
            await self.live_sessions.update(
                existing,
                {
                    "tags": tags,
                    "mode": payload.mode,
                    "token_encrypted": encrypted,
                    "continuation": [],
                    "last_used_at": utcnow(),
                    "expires_at": expires_at,
                },
            )
        return await self.poll_live(organization_id=organization_id, connector_id=connector_id)

    async def poll_live(self, *, organization_id: str, connector_id: str) -> CanaryLiveRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        session = await self.live_sessions.get_for_connector(
            organization_id=organization_id, connector_id=connector_id
        )
        if session is None:
            raise BadRequestError("Start live data before polling it.")
        adapter = self._adapter(connector)
        context = self._context(connector)
        token = self.cipher.decrypt_text(session.token_encrypted)
        try:
            if session.expires_at <= utcnow():
                raise CanaryApiError("Live-data token expired.", category="live_token")
            batch = await adapter.get_live_data(
                context, token, continuation=session.continuation or None
            )
        except CanaryApiError as exc:
            if exc.category != "live_token":
                raise
            token = await adapter.get_live_data_token(
                context, session.tags, mode=session.mode, include_quality=True
            )
            await self.live_sessions.update(
                session,
                {
                    "token_encrypted": self.cipher.encrypt_text(token),
                    "continuation": [],
                    "expires_at": utcnow() + timedelta(minutes=4),
                },
            )
            batch = await adapter.get_live_data(context, token)
        await self._persist_live_batch(connector=connector, batch=batch)
        state = await self._state(connector)
        await self.states.update(state, {"last_attempt_at": utcnow()})
        await self.live_sessions.update(
            session,
            {
                "continuation": batch.continuation,
                "last_used_at": utcnow(),
                "expires_at": utcnow() + timedelta(minutes=4),
            },
        )
        return CanaryLiveRead(
            tags=session.tags,
            data=self._point_map(batch),
            continuation=batch.continuation,
            expires_at=session.expires_at,
            simulated=self._is_simulated(connector),
        )

    async def stop_live(self, *, organization_id: str, connector_id: str) -> None:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        session = await self.live_sessions.get_for_connector(
            organization_id=organization_id, connector_id=connector_id
        )
        if session is None:
            return
        try:
            await self._adapter(connector).revoke_live_data_token(
                self._context(connector), self.cipher.decrypt_text(session.token_encrypted)
            )
        except CanaryApiError:
            pass
        await self.session.delete(session)
        await self.session.flush()

    async def _persist_live_batch(self, *, connector: Connector, batch: Any) -> None:
        now = utcnow()
        for source_tag_id, points in batch.data.items():
            tag = await self.tags.get_by_source(
                organization_id=connector.organization_id,
                connector_id=connector.id,
                source_tag_id=source_tag_id,
            )
            if tag is None:
                continue
            await self._persist_tag_points(
                connector=connector,
                tag=tag,
                points=points,
                aggregate_name=None,
                aggregate_interval=None,
                now=now,
            )

    # ------------------------------------------------------------------
    # Synchronization
    # ------------------------------------------------------------------
    async def update_sync_settings(
        self,
        *,
        organization_id: str,
        connector_id: str,
        payload: CanarySyncSettings,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> CanarySyncStateRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        state = await self._state(connector)
        values = payload.model_dump(exclude_unset=True)
        if values:
            await self.states.update(state, values)
        await self.audit.record(
            organization_id=organization_id,
            action="canary.sync.settings_updated",
            entity_type="connector",
            entity_id=connector_id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            after=values,
            request_id=request_id,
        )
        return CanarySyncStateRead.model_validate(state)

    async def pause_sync(
        self,
        *,
        organization_id: str,
        connector_id: str,
        paused: bool,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> CanarySyncStateRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        state = await self._state(connector)
        await self.states.update(
            state, {"paused": paused, "status": "paused" if paused else "idle"}
        )
        await self.audit.record(
            organization_id=organization_id,
            action="canary.sync.paused" if paused else "canary.sync.resumed",
            entity_type="connector",
            entity_id=connector_id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            request_id=request_id,
        )
        return CanarySyncStateRead.model_validate(state)

    async def sync(
        self,
        *,
        organization_id: str,
        connector_id: str,
        start_time: str | None = None,
        end_time: str | None = None,
        actor_user_id: str | None = None,
        request_id: str | None = None,
    ) -> CanarySyncRead:
        connector = await self._connector(
            organization_id=organization_id, connector_id=connector_id
        )
        state = await self.states.get_for_update(
            organization_id=organization_id, connector_id=connector_id
        )
        if state is None:
            state = await self._state(connector)
        if state.paused:
            raise BadRequestError("Canary synchronization is paused.")
        now = utcnow()
        if (
            state.status == "running"
            and state.lock_expires_at is not None
            and state.lock_expires_at > now
        ):
            raise ConflictError("A Canary synchronization is already running.")
        lock_token = secrets.token_urlsafe(24)
        await self.states.update(
            state,
            {
                "status": "running",
                "lock_token": lock_token,
                "lock_expires_at": now + timedelta(minutes=30),
                "last_attempt_at": now,
            },
        )
        run = await self.runs.create(
            organization_id=organization_id,
            connector_id=connector_id,
            run_type=ConnectorRunType.SYNC,
            cursor_before=str((state.checkpoint or {}).get("last_source_at") or "") or None,
            metadata_json={"simulated": self._is_simulated(connector), "request_id": request_id},
        )
        try:
            result = await self._run_sync(
                connector=connector,
                state=state,
                run_id=run.id,
                start_time=start_time,
                end_time=end_time,
                actor_user_id=actor_user_id,
                request_id=request_id,
            )
            return result
        except CanaryApiError as exc:
            run.status = ConnectorRunStatus.FAILED
            run.completed_at = utcnow()
            run.error_message = exc.message[:2000]
            await self.session.flush()
            await self.states.update(
                state,
                {
                    "status": "error",
                    "last_error": exc.message[:2000],
                    "last_error_at": utcnow(),
                    "last_run_id": run.id,
                },
            )
            connector.status = ConnectorStatus.ERROR
            connector.last_error = exc.message[:2000]
            connector.last_error_at = utcnow()
            connector.consecutive_failures += 1
            await self.session.flush()
            await self.audit.record(
                organization_id=organization_id,
                action="canary.sync.failed",
                entity_type="connector",
                entity_id=connector_id,
                actor_user_id=actor_user_id,
                actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
                after={"category": exc.category, "status": exc.status, "run_id": run.id},
                request_id=request_id,
            )
            return CanarySyncRead(
                run_id=run.id,
                connector_id=connector_id,
                status="failed",
                records_received=0,
                records_ingested=0,
                records_duplicate=0,
                records_missing=0,
                records_bad_quality=0,
                tags_synced=0,
                simulated=self._is_simulated(connector),
                error=exc.message,
            )
        finally:
            if state.lock_token == lock_token:
                state.lock_token = None
                state.lock_expires_at = None
            await self.session.flush()

    async def _run_sync(
        self,
        *,
        connector: Connector,
        state: CanarySyncState,
        run_id: str,
        start_time: str | None,
        end_time: str | None,
        actor_user_id: str | None,
        request_id: str | None,
    ) -> CanarySyncRead:
        config = self._config(connector)
        tags = await self.tags.list_monitored(
            organization_id=connector.organization_id, connector_id=connector.id
        )
        if not tags:
            raise BadRequestError(
                "Select and monitor at least one Canary tag before synchronizing."
            )
        now = utcnow()
        end = self._parse_datetime(end_time) or now
        checkpoint_at = self._parse_datetime(
            str((state.checkpoint or {}).get("last_source_at") or "")
        )
        if start_time:
            start = self._parse_datetime(start_time) or (
                end - timedelta(hours=config.historical_window_hours)
            )
        elif checkpoint_at:
            overlap = max(config.expected_interval_seconds * 2, 60)
            start = checkpoint_at - timedelta(seconds=overlap)
        else:
            start = end - timedelta(
                hours=state.historical_window_hours or config.historical_window_hours
            )
        if start >= end:
            start = end - timedelta(hours=1)
        adapter = self._adapter(connector)
        context = self._context(connector)
        received = 0
        inserted = 0
        missing = 0
        bad_quality = 0
        last_source_at: datetime | None = None
        simulated = self._is_simulated(connector)
        source_tags = [tag.source_tag_id for tag in tags]
        for offset in range(0, len(source_tags), 200):
            batch = await self._fetch_window(
                adapter=adapter,
                context=context,
                tags=source_tags[offset : offset + 200],
                start=start,
                end=end,
                config=config,
            )
            for tag in tags:
                points = batch.data.get(tag.source_tag_id) or []
                if not points:
                    continue
                counts = await self._persist_tag_points(
                    connector=connector,
                    tag=tag,
                    points=points,
                    aggregate_name=config.aggregate_name,
                    aggregate_interval=config.aggregate_interval,
                    now=now,
                )
                received += counts["received"]
                inserted += counts["inserted"]
                missing += counts["missing"]
                bad_quality += counts["bad_quality"]
                latest = max(
                    (point.timestamp for point in points if point.value is not None), default=None
                )
                if latest and (last_source_at is None or latest > last_source_at):
                    last_source_at = latest
        duplicate = max(0, received - inserted - missing)
        status = "succeeded"
        if inserted == 0 and received > 0 and missing == received:
            status = "partial"
        run = await self.runs.get(organization_id=connector.organization_id, entity_id=run_id)
        if run is not None:
            run.status = (
                ConnectorRunStatus.SUCCEEDED
                if status == "succeeded"
                else ConnectorRunStatus.PARTIAL
            )
            run.completed_at = utcnow()
            run.records_received = received
            run.records_valid = received - missing
            run.records_ingested = inserted
            run.records_duplicate = duplicate
            run.records_failed = 0
            run.cursor_after = last_source_at.isoformat() if last_source_at else None
            run.metadata_json = {
                **(run.metadata_json or {}),
                "records_missing": missing,
                "records_bad_quality": bad_quality,
                "tags_synced": len(tags),
                "simulated": simulated,
            }
            await self.session.flush()
        checkpoint = dict(state.checkpoint or {})
        if last_source_at:
            checkpoint["last_source_at"] = last_source_at.isoformat()
        checkpoint["last_sync_at"] = utcnow().isoformat()
        checkpoint["last_tag_count"] = len(tags)
        await self.states.update(
            state,
            {
                "status": "idle",
                "checkpoint": checkpoint,
                "last_success_at": utcnow(),
                "last_error": None,
                "last_error_at": None,
                "last_run_id": run_id,
            },
        )
        connector.status = ConnectorStatus.ACTIVE
        connector.last_synced_at = utcnow()
        connector.last_error = None
        connector.last_error_at = None
        connector.consecutive_failures = 0
        await self.session.flush()
        await self.audit.record(
            organization_id=connector.organization_id,
            action="canary.sync.completed",
            entity_type="connector",
            entity_id=connector.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.USER if actor_user_id else ActorType.SYSTEM,
            after={
                "run_id": run_id,
                "received": received,
                "inserted": inserted,
                "duplicate": duplicate,
                "missing": missing,
                "bad_quality": bad_quality,
            },
            request_id=request_id,
        )
        return CanarySyncRead(
            run_id=run_id,
            connector_id=connector.id,
            status=status,
            records_received=received,
            records_ingested=inserted,
            records_duplicate=duplicate,
            records_missing=missing,
            records_bad_quality=bad_quality,
            tags_synced=len(tags),
            window_start=start,
            window_end=end,
            simulated=simulated,
        )

    async def _fetch_window(
        self,
        *,
        adapter: CanaryConnector,
        context: ConnectorContext,
        tags: list[str],
        start: datetime,
        end: datetime,
        config: CanaryConnectorConfig,
    ) -> CanaryTagDataBatch:
        combined: dict[str, list[CanaryPoint]] = {}
        continuation: list[str] = []
        for _ in range(config.max_batches):
            batch = await adapter.get_tag_data(
                context,
                tags,
                start_time=start.isoformat(),
                end_time=end.isoformat(),
                aggregate_name=config.aggregate_name,
                aggregate_interval=config.aggregate_interval,
                include_quality=config.include_quality,
                include_bounds=config.include_bounds,
                max_size=config.max_size,
                continuation=continuation or None,
                use_tag_data2=config.use_tag_data2,
            )
            for tag, points in batch.data.items():
                combined.setdefault(tag, []).extend(points)
            continuation = batch.continuation
            if not continuation:
                break
        return CanaryTagDataBatch(data=combined, continuation=continuation)

    async def _persist_tag_points(
        self,
        *,
        connector: Connector,
        tag: CanaryTag,
        points: list[CanaryPoint],
        aggregate_name: str | None,
        aggregate_interval: str | None,
        now: datetime,
    ) -> dict[str, int]:
        industrial = await self._ensure_industrial_tag(connector=connector, tag=tag)
        rows: list[dict[str, Any]] = []
        missing = 0
        bad_quality = 0
        simulated = self._is_simulated(connector)
        source = "canary-simulated" if simulated else "canary"
        for point in points:
            category = normalize_quality(point.quality_code, point.quality_description)
            if category == "MISSING" or point.value is None:
                missing += 1
                tag.last_quality_code = point.quality_code
                tag.last_quality_description = point.quality_description
                tag.last_quality_category = category
                continue
            if category in {"BAD", "UNCERTAIN", "UNKNOWN"}:
                bad_quality += 1
            reading_quality = (
                ReadingQuality.GOOD
                if category == "GOOD"
                else ReadingQuality.BAD
                if category == "BAD"
                else ReadingQuality.UNCERTAIN
            )
            value_float: float | None = None
            value_text: str | None = None
            value_json: dict[str, Any] | None = None
            if isinstance(point.value, bool):
                value_json = {"value": point.value}
            elif isinstance(point.value, (int, float)):
                value_float = float(point.value)
            elif isinstance(point.value, str):
                if len(point.value) <= 255:
                    value_text = point.value
                else:
                    value_json = {"value": point.value[:4000]}
            elif isinstance(point.value, dict):
                value_json = point.value
            else:
                value_json = {"value": point.value}
            source_id = self._source_reading_id(
                tag.source_tag_id,
                point.timestamp_text,
                aggregate_name,
                aggregate_interval,
            )
            rows.append(
                {
                    "id": new_uuid(),
                    "organization_id": connector.organization_id,
                    "tag_id": industrial.id,
                    "value_float": value_float,
                    "value_text": value_text,
                    "value_json": value_json,
                    "quality": reading_quality,
                    "recorded_at": point.timestamp,
                    "ingested_at": now,
                    "source": source,
                    "source_reading_id": source_id,
                    "source_timestamp_text": point.timestamp_text[:80],
                    "source_quality_code": point.quality_code,
                    "source_quality_description": (point.quality_description or "")[:160] or None,
                    "source_quality_category": category,
                    "data_origin": "SIMULATED" if simulated else "REAL",
                    "is_aggregate": bool(aggregate_name),
                    "aggregate_name": aggregate_name,
                    "aggregate_interval": aggregate_interval,
                    "metadata_json": {
                        "canary_tag_id": tag.id,
                        "source_tag_id": tag.source_tag_id,
                        "simulated": simulated,
                        "original_value": point.value,
                    },
                }
            )
        inserted = 0
        for offset in range(0, len(rows), 500):
            result = await self.session.execute(
                insert(SensorReading).prefix_with("IGNORE").values(rows[offset : offset + 500])
            )
            inserted += max(0, int(result.rowcount or 0))
        last_point = points[-1] if points else None
        if last_point is not None:
            tag.last_quality_code = last_point.quality_code
            tag.last_quality_description = last_point.quality_description
            tag.last_quality_category = normalize_quality(
                last_point.quality_code, last_point.quality_description
            )
            if last_point.value is not None:
                if tag.last_source_at is None or last_point.timestamp > tag.last_source_at:
                    tag.last_source_at = last_point.timestamp
        tag.last_ingested_at = now if inserted else tag.last_ingested_at
        self._refresh_tag_freshness(tag, now)
        await self.session.flush()
        return {
            "received": len(points),
            "inserted": inserted,
            "missing": missing,
            "bad_quality": bad_quality,
        }

    async def _ensure_industrial_tag(
        self, *, connector: Connector, tag: CanaryTag
    ) -> IndustrialTag:
        tag_key = f"canary:{connector.id}:{tag.source_tag_id}"
        existing = await self.industrial_tags.get_by_key(
            organization_id=connector.organization_id, tag_key=tag_key
        )
        data_type = self._tag_data_type(tag.data_type)
        values: dict[str, Any] = {
            "name": tag.name,
            "description": tag.description,
            "data_type": data_type,
            "unit": tag.engineering_unit,
            "machine_id": tag.machine_id,
            "production_line_id": tag.production_line_id,
            "is_active": tag.monitoring_enabled,
            "metadata_json": {
                "canary_tag_id": tag.id,
                "connector_id": connector.id,
                "source_tag_id": tag.source_tag_id,
                "simulated": self._is_simulated(connector),
            },
        }
        if existing is None:
            return await self.industrial_tags.add(
                IndustrialTag(
                    organization_id=connector.organization_id,
                    tag_key=tag_key,
                    **values,
                )
            )
        return await self.industrial_tags.update(existing, values)

    @staticmethod
    def _tag_data_type(value: str | None) -> TagDataType:
        text = (value or "").strip().lower()
        if text in {"boolean", "bool"}:
            return TagDataType.BOOLEAN
        if text in {"string", "text"}:
            return TagDataType.STRING
        if text in {"json", "object"}:
            return TagDataType.JSON
        return TagDataType.NUMERIC

    @staticmethod
    def _source_reading_id(
        tag: str,
        timestamp_text: str,
        aggregate_name: str | None,
        aggregate_interval: str | None,
    ) -> str:
        raw = f"{tag}|{timestamp_text}|{aggregate_name or 'raw'}|{aggregate_interval or ''}"
        return raw if len(raw) <= 255 else hashlib.sha256(raw.encode()).hexdigest()

    # ------------------------------------------------------------------
    # Freshness helpers
    # ------------------------------------------------------------------
    def _default_thresholds(self, tag: CanaryTag) -> tuple[int, int]:
        return (
            tag.delayed_after_seconds or 180,
            tag.stale_after_seconds or 900,
        )

    def _tag_freshness(self, tag: CanaryTag, thresholds: tuple[int, int], now: datetime) -> str:
        delayed, stale = thresholds
        return freshness_state(
            tag.last_source_at,
            delayed_after_seconds=delayed,
            stale_after_seconds=stale,
            now=now,
        )

    def _refresh_tag_freshness(self, tag: CanaryTag, now: datetime) -> None:
        tag.last_freshness = self._tag_freshness(tag, self._default_thresholds(tag), now)

    @staticmethod
    def _point_map(batch: CanaryTagDataBatch) -> dict[str, list[CanaryPointRead]]:
        result: dict[str, list[CanaryPointRead]] = {}
        for tag, points in batch.data.items():
            result[tag] = [
                CanaryPointRead(
                    timestamp=point.timestamp,
                    timestamp_text=point.timestamp_text,
                    value=point.value,
                    quality_code=point.quality_code,
                    quality_description=point.quality_description,
                    quality_category=normalize_quality(
                        point.quality_code, point.quality_description
                    ),
                )
                for point in points
            ]
        return result

    @staticmethod
    def _string_property(properties: dict[str, Any], *names: str) -> str | None:
        for name in names:
            value = properties.get(name)
            if value is not None and str(value).strip():
                return str(value).strip()
        return None

    @staticmethod
    def _normalise_mapping_key(value: str | None) -> str:
        return re.sub(r"[^a-z0-9]", "", (value or "").lower())

    @staticmethod
    def _parse_datetime(value: str | None) -> datetime | None:
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(UTC).replace(tzinfo=None)
        return parsed

    # ------------------------------------------------------------------
    # Scheduled jobs
    # ------------------------------------------------------------------
    async def sync_due(self, *, organization_id: str, limit: int = 20) -> int:
        states = await self.states.list_due(organization_id=organization_id, limit=limit)
        count = 0
        now = utcnow()
        for state in states:
            if state.last_attempt_at is not None:
                interval = max(state.live_interval_seconds, 30)
                if state.last_attempt_at > now - timedelta(seconds=interval):
                    continue
            try:
                result = await self.sync(
                    organization_id=organization_id,
                    connector_id=state.connector_id,
                )
                if result.status != "failed":
                    count += 1
            except Exception:
                logger.exception(
                    "canary_scheduled_sync_failed",
                    extra={
                        "event": "canary_scheduled_sync_failed",
                        "connector_id": state.connector_id,
                    },
                )
        return count

    async def poll_live_due(self, *, organization_id: str, limit: int = 20) -> int:
        states = await self.states.list_due(organization_id=organization_id, limit=limit)
        count = 0
        now = utcnow()
        for state in states:
            if not state.live_enabled:
                continue
            if state.last_attempt_at is not None:
                if state.last_attempt_at > now - timedelta(
                    seconds=max(5, state.live_interval_seconds)
                ):
                    continue
            session = await self.live_sessions.get_for_connector(
                organization_id=organization_id, connector_id=state.connector_id
            )
            if session is None:
                continue
            await self.poll_live(organization_id=organization_id, connector_id=state.connector_id)
            count += 1
        return count

    async def delete_connection_state(self, *, organization_id: str, connector_id: str) -> None:
        state = await self.states.get_for_connector(
            organization_id=organization_id, connector_id=connector_id
        )
        if state is not None:
            await self.states.delete(state)
        await self.session.execute(
            delete(CanaryTag).where(
                CanaryTag.organization_id == organization_id,
                CanaryTag.connector_id == connector_id,
            )
        )
        await self.session.flush()
