"""Connector, account and source-event repositories."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select

from app.models.enums import ConnectorStatus, ConnectorType
from app.models.integration import ConnectedAccount, Connector, SourceEvent
from app.repositories.base import BaseRepository, utcnow


class ConnectorRepository(BaseRepository[Connector]):
    model = Connector

    async def get_by_id_global(self, connector_id: str) -> Connector | None:
        stmt = select(Connector).where(
            Connector.id == connector_id,
            Connector.deleted_at.is_(None),
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_by_type(
        self,
        *,
        organization_id: str,
        connector_type: ConnectorType,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Connector]:
        stmt = (
            select(Connector)
            .where(
                *self._scoped_where(organization_id),
                Connector.connector_type == connector_type,
            )
            .order_by(Connector.name)
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_by_name(self, *, organization_id: str, name: str) -> Connector | None:
        stmt = select(Connector).where(
            *self._scoped_where(organization_id),
            Connector.name == name,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_webhook_key(self, *, webhook_key: str) -> Connector | None:
        stmt = select(Connector).where(
            Connector.webhook_key == webhook_key,
            Connector.deleted_at.is_(None),
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def create(
        self,
        *,
        organization_id: str,
        name: str,
        connector_type: ConnectorType,
        status: ConnectorStatus = ConnectorStatus.INACTIVE,
        description: str | None = None,
        config: dict[str, Any] | None = None,
        credentials_ref: str | None = None,
        credentials_encrypted: str | None = None,
        webhook_key: str | None = None,
        webhook_secret_encrypted: str | None = None,
        webhook_enabled: bool = False,
        is_active: bool = True,
        metadata_json: dict[str, Any] | None = None,
    ) -> Connector:
        return await self.add(
            Connector(
                organization_id=organization_id,
                name=name,
                connector_type=connector_type,
                status=status,
                description=description,
                config=config or {},
                credentials_ref=credentials_ref,
                credentials_encrypted=credentials_encrypted,
                webhook_key=webhook_key,
                webhook_secret_encrypted=webhook_secret_encrypted,
                webhook_enabled=webhook_enabled,
                is_active=is_active,
                metadata_json=metadata_json or {},
            )
        )


class ConnectedAccountRepository(BaseRepository[ConnectedAccount]):
    model = ConnectedAccount

    async def get_by_external(
        self, *, organization_id: str, connector_id: str, external_account_id: str
    ) -> ConnectedAccount | None:
        stmt = select(ConnectedAccount).where(
            *self._scoped_where(organization_id),
            ConnectedAccount.connector_id == connector_id,
            ConnectedAccount.external_account_id == external_account_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_for_connector(
        self, *, organization_id: str, connector_id: str
    ) -> list[ConnectedAccount]:
        stmt = (
            select(ConnectedAccount)
            .where(
                *self._scoped_where(organization_id),
                ConnectedAccount.connector_id == connector_id,
            )
            .order_by(ConnectedAccount.display_name)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def create(
        self,
        *,
        organization_id: str,
        connector_id: str,
        external_account_id: str,
        display_name: str,
        account_type: str | None = None,
        status: ConnectorStatus = ConnectorStatus.ACTIVE,
        scopes: list[str] | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> ConnectedAccount:
        return await self.add(
            ConnectedAccount(
                organization_id=organization_id,
                connector_id=connector_id,
                external_account_id=external_account_id,
                display_name=display_name,
                account_type=account_type,
                status=status,
                scopes=scopes or [],
                metadata_json=metadata_json or {},
            )
        )


class SourceEventRepository(BaseRepository[SourceEvent]):
    model = SourceEvent

    async def get_by_identity(
        self, *, organization_id: str, source: str, source_record_id: str, event_type: str
    ) -> SourceEvent | None:
        stmt = select(SourceEvent).where(
            self._tenant_clause(organization_id),
            SourceEvent.source == source,
            SourceEvent.source_record_id == source_record_id,
            SourceEvent.event_type == event_type,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_filtered(
        self,
        *,
        organization_id: str,
        source: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[SourceEvent]:
        conditions = [self._tenant_clause(organization_id)]
        if source:
            conditions.append(SourceEvent.source == source)
        stmt = (
            select(SourceEvent)
            .where(*conditions)
            .order_by(SourceEvent.occurred_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def create(
        self,
        *,
        organization_id: str,
        source: str,
        source_record_id: str,
        event_type: str,
        occurred_at: datetime,
        payload: dict[str, Any] | None = None,
        connector_id: str | None = None,
        connected_account_id: str | None = None,
        checksum: str | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> SourceEvent:
        return await self.add(
            SourceEvent(
                organization_id=organization_id,
                source=source,
                source_record_id=source_record_id,
                event_type=event_type,
                occurred_at=occurred_at,
                payload=payload or {},
                connector_id=connector_id,
                connected_account_id=connected_account_id,
                checksum=checksum,
                metadata_json=metadata_json or {},
            )
        )

    async def mark_processed(self, event: SourceEvent, *, error: str | None = None) -> SourceEvent:
        event.processed_at = utcnow()
        event.error_message = error
        await self._session.flush()
        return event
