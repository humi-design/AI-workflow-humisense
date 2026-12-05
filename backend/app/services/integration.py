"""Connector, connected account and source-event service."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base import ConnectorRegistry
from app.core.config import Settings
from app.core.errors import NotFoundError
from app.models.integration import ConnectedAccount, Connector, SourceEvent
from app.models.work import WorkItem
from app.repositories.integration import (
    ConnectedAccountRepository,
    ConnectorRepository,
    SourceEventRepository,
)
from app.schemas.integration import (
    ConnectedAccountCreate,
    ConnectorCreate,
    SourceEventCreate,
    SourceEventWorkItemCreate,
)
from app.services.connectors import ConnectorService
from app.services.validation import require_connected_account, require_connector
from app.services.work import WorkItemService


class IntegrationService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings | None = None,
        registry: ConnectorRegistry | None = None,
    ) -> None:
        self.session = session
        self.connector_service = ConnectorService(
            session, settings=settings, registry=registry
        )
        self.connectors = ConnectorRepository(session)
        self.accounts = ConnectedAccountRepository(session)
        self.events = SourceEventRepository(session)
        self.work_items = WorkItemService(session)

    async def create_connector(
        self, *, organization_id: str, payload: ConnectorCreate
    ) -> Connector:
        return await self.connector_service.create_connector(
            organization_id=organization_id, payload=payload
        )

    async def list_connectors(
        self, *, organization_id: str, limit: int = 50, offset: int = 0
    ) -> list[Connector]:
        return await self.connector_service.list_connectors(
            organization_id=organization_id, limit=limit, offset=offset
        )

    async def get_connector(self, *, organization_id: str, connector_id: str) -> Connector:
        return await self.connector_service.get_connector(
            organization_id=organization_id, connector_id=connector_id
        )

    async def create_account(
        self, *, organization_id: str, payload: ConnectedAccountCreate
    ) -> ConnectedAccount:
        await require_connector(
            self.session,
            organization_id=organization_id,
            connector_id=payload.connector_id,
        )
        return await self.accounts.create(
            organization_id=organization_id, **payload.model_dump()
        )

    async def list_accounts(
        self, *, organization_id: str, connector_id: str | None = None
    ) -> list[ConnectedAccount]:
        if connector_id is not None:
            await self.get_connector(
                organization_id=organization_id, connector_id=connector_id
            )
            return await self.accounts.list_for_connector(
                organization_id=organization_id, connector_id=connector_id
            )
        return await self.accounts.list(organization_id=organization_id, limit=200)

    async def ingest_event(
        self, *, organization_id: str, payload: SourceEventCreate
    ) -> SourceEvent:
        existing = await self.events.get_by_identity(
            organization_id=organization_id,
            source=payload.source,
            source_record_id=payload.source_record_id,
            event_type=payload.event_type,
        )
        if existing is not None:
            return existing
        await require_connector(
            self.session,
            organization_id=organization_id,
            connector_id=payload.connector_id,
        )
        await require_connected_account(
            self.session,
            organization_id=organization_id,
            account_id=payload.connected_account_id,
        )
        return await self.events.create(
            organization_id=organization_id, **payload.model_dump()
        )

    async def list_events(
        self,
        *,
        organization_id: str,
        source: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[SourceEvent]:
        return await self.events.list_filtered(
            organization_id=organization_id,
            source=source,
            limit=limit,
            offset=offset,
        )

    async def get_event(self, *, organization_id: str, event_id: str) -> SourceEvent:
        event = await self.events.get(organization_id=organization_id, entity_id=event_id)
        if event is None:
            raise NotFoundError("The source event was not found.")
        return event

    async def create_work_item_from_event(
        self,
        *,
        organization_id: str,
        event_id: str,
        payload: SourceEventWorkItemCreate,
    ) -> WorkItem:
        event = await self.get_event(organization_id=organization_id, event_id=event_id)
        return await self.work_items.create_from_event(
            organization_id=organization_id, event=event, payload=payload
        )
