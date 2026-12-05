"""Connector run, delivery and quarantine repositories."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select

from app.models.enums import (
    ConnectorDeliveryStatus,
    ConnectorQuarantineStatus,
    ConnectorRunStatus,
    ConnectorRunType,
)
from app.models.ingestion import ConnectorDelivery, ConnectorQuarantine, ConnectorRun
from app.repositories.base import BaseRepository, utcnow


class ConnectorRunRepository(BaseRepository[ConnectorRun]):
    model = ConnectorRun

    async def create(
        self,
        *,
        organization_id: str,
        connector_id: str,
        run_type: ConnectorRunType,
        status: ConnectorRunStatus = ConnectorRunStatus.RUNNING,
        cursor_before: str | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> ConnectorRun:
        return await self.add(
            ConnectorRun(
                organization_id=organization_id,
                connector_id=connector_id,
                run_type=run_type,
                status=status,
                started_at=utcnow(),
                cursor_before=cursor_before,
                metadata_json=metadata_json or {},
            )
        )

    async def list_for_connector(
        self,
        *,
        organization_id: str,
        connector_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ConnectorRun]:
        stmt = (
            select(ConnectorRun)
            .where(
                *self._scoped_where(organization_id),
                ConnectorRun.connector_id == connector_id,
            )
            .order_by(ConnectorRun.started_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def latest_for_connector(
        self, *, organization_id: str, connector_id: str
    ) -> ConnectorRun | None:
        stmt = (
            select(ConnectorRun)
            .where(
                *self._scoped_where(organization_id),
                ConnectorRun.connector_id == connector_id,
            )
            .order_by(ConnectorRun.started_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def last_success(
        self, *, organization_id: str, connector_id: str
    ) -> ConnectorRun | None:
        stmt = (
            select(ConnectorRun)
            .where(
                *self._scoped_where(organization_id),
                ConnectorRun.connector_id == connector_id,
                ConnectorRun.status == ConnectorRunStatus.SUCCEEDED,
            )
            .order_by(ConnectorRun.completed_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()


class ConnectorDeliveryRepository(BaseRepository[ConnectorDelivery]):
    model = ConnectorDelivery

    async def get_by_key(
        self, *, organization_id: str, connector_id: str, delivery_key: str
    ) -> ConnectorDelivery | None:
        stmt = select(ConnectorDelivery).where(
            *self._scoped_where(organization_id),
            ConnectorDelivery.connector_id == connector_id,
            ConnectorDelivery.delivery_key == delivery_key,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def create(
        self,
        *,
        organization_id: str,
        connector_id: str,
        run_id: str | None,
        delivery_key: str,
        source: str,
        source_record_id: str,
        event_type: str,
        checksum: str | None,
        payload: dict[str, Any],
        status: ConnectorDeliveryStatus = ConnectorDeliveryStatus.RECEIVED,
        attempts: int = 0,
    ) -> ConnectorDelivery:
        return await self.add(
            ConnectorDelivery(
                organization_id=organization_id,
                connector_id=connector_id,
                run_id=run_id,
                delivery_key=delivery_key,
                source=source,
                source_record_id=source_record_id,
                event_type=event_type,
                checksum=checksum,
                payload=payload,
                status=status,
                attempts=attempts,
            )
        )

    async def list_for_connector(
        self,
        *,
        organization_id: str,
        connector_id: str,
        status: ConnectorDeliveryStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ConnectorDelivery]:
        conditions = [
            *self._scoped_where(organization_id),
            ConnectorDelivery.connector_id == connector_id,
        ]
        if status is not None:
            conditions.append(ConnectorDelivery.status == status)
        stmt = (
            select(ConnectorDelivery)
            .where(*conditions)
            .order_by(ConnectorDelivery.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_due_retry(
        self, *, now: datetime | None = None, limit: int = 100
    ) -> list[ConnectorDelivery]:
        moment = now or utcnow()
        stmt = (
            select(ConnectorDelivery)
            .where(
                ConnectorDelivery.status == ConnectorDeliveryStatus.FAILED,
                ConnectorDelivery.next_retry_at.is_not(None),
                ConnectorDelivery.next_retry_at <= moment,
            )
            .order_by(ConnectorDelivery.next_retry_at)
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class ConnectorQuarantineRepository(BaseRepository[ConnectorQuarantine]):
    model = ConnectorQuarantine

    async def get_by_delivery(
        self, *, organization_id: str, delivery_id: str
    ) -> ConnectorQuarantine | None:
        stmt = select(ConnectorQuarantine).where(
            *self._scoped_where(organization_id),
            ConnectorQuarantine.delivery_id == delivery_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def create(
        self,
        *,
        organization_id: str,
        connector_id: str,
        delivery_id: str,
        run_id: str | None,
        error_code: str,
        error_message: str,
        payload: dict[str, Any],
        attempts: int = 1,
        status: ConnectorQuarantineStatus = ConnectorQuarantineStatus.OPEN,
        metadata_json: dict[str, Any] | None = None,
    ) -> ConnectorQuarantine:
        return await self.add(
            ConnectorQuarantine(
                organization_id=organization_id,
                connector_id=connector_id,
                delivery_id=delivery_id,
                run_id=run_id,
                error_code=error_code,
                error_message=error_message,
                payload=payload,
                attempts=attempts,
                status=status,
                metadata_json=metadata_json or {},
            )
        )

    async def list_for_connector(
        self,
        *,
        organization_id: str,
        connector_id: str,
        status: ConnectorQuarantineStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ConnectorQuarantine]:
        conditions = [
            *self._scoped_where(organization_id),
            ConnectorQuarantine.connector_id == connector_id,
        ]
        if status is not None:
            conditions.append(ConnectorQuarantine.status == status)
        stmt = (
            select(ConnectorQuarantine)
            .where(*conditions)
            .order_by(ConnectorQuarantine.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def count_open(self, *, organization_id: str, connector_id: str) -> int:
        stmt = (
            select(func.count())
            .select_from(ConnectorQuarantine)
            .where(
                *self._scoped_where(organization_id),
                ConnectorQuarantine.connector_id == connector_id,
                ConnectorQuarantine.status == ConnectorQuarantineStatus.OPEN,
            )
        )
        return int((await self._session.execute(stmt)).scalar_one())
