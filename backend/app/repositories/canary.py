"""Organization-scoped repositories for Canary integration state."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select

from app.models.canary import (
    CanaryAsset,
    CanaryHealthRecord,
    CanaryLiveSession,
    CanaryMappingEvent,
    CanarySyncState,
    CanaryTag,
)
from app.repositories.base import BaseRepository


class CanaryTagRepository(BaseRepository[CanaryTag]):
    model = CanaryTag

    async def get_by_source(
        self, *, organization_id: str, connector_id: str, source_tag_id: str
    ) -> CanaryTag | None:
        stmt = select(CanaryTag).where(
            *self._scoped_where(organization_id),
            CanaryTag.connector_id == connector_id,
            CanaryTag.source_tag_id == source_tag_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_for_connector(
        self,
        *,
        organization_id: str,
        connector_id: str,
        selected: bool | None = None,
        search: str | None = None,
        machine_id: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> list[CanaryTag]:
        conditions = [
            *self._scoped_where(organization_id),
            CanaryTag.connector_id == connector_id,
        ]
        if selected is not None:
            conditions.append(CanaryTag.is_selected.is_(selected))
        if search:
            conditions.append(CanaryTag.source_tag_id.like(f"%{search}%"))
        if machine_id:
            conditions.append(CanaryTag.machine_id == machine_id)
        stmt = (
            select(CanaryTag)
            .where(*conditions)
            .order_by(CanaryTag.source_tag_id)
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def count_for_connector(
        self,
        *,
        organization_id: str,
        connector_id: str,
        selected: bool | None = None,
        search: str | None = None,
        machine_id: str | None = None,
    ) -> int:
        conditions = [
            *self._scoped_where(organization_id),
            CanaryTag.connector_id == connector_id,
        ]
        if selected is not None:
            conditions.append(CanaryTag.is_selected.is_(selected))
        if search:
            conditions.append(CanaryTag.source_tag_id.like(f"%{search}%"))
        if machine_id:
            conditions.append(CanaryTag.machine_id == machine_id)
        stmt = select(func.count()).select_from(CanaryTag).where(*conditions)
        return int((await self._session.execute(stmt)).scalar_one())

    async def list_monitored(self, *, organization_id: str, connector_id: str) -> list[CanaryTag]:
        stmt = (
            select(CanaryTag)
            .where(
                *self._scoped_where(organization_id),
                CanaryTag.connector_id == connector_id,
                CanaryTag.is_selected.is_(True),
                CanaryTag.monitoring_enabled.is_(True),
            )
            .order_by(CanaryTag.source_tag_id)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class CanaryAssetRepository(BaseRepository[CanaryAsset]):
    model = CanaryAsset

    async def get_by_instance(
        self,
        *,
        organization_id: str,
        connector_id: str,
        view_name: str,
        asset_type: str,
        instance_path: str,
    ) -> CanaryAsset | None:
        stmt = select(CanaryAsset).where(
            *self._scoped_where(organization_id),
            CanaryAsset.connector_id == connector_id,
            CanaryAsset.view_name == view_name,
            CanaryAsset.asset_type == asset_type,
            CanaryAsset.instance_path == instance_path,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_for_connector(
        self,
        *,
        organization_id: str,
        connector_id: str,
        limit: int = 1000,
        offset: int = 0,
    ) -> list[CanaryAsset]:
        stmt = (
            select(CanaryAsset)
            .where(
                *self._scoped_where(organization_id),
                CanaryAsset.connector_id == connector_id,
            )
            .order_by(CanaryAsset.asset_type, CanaryAsset.instance_path)
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class CanarySyncStateRepository(BaseRepository[CanarySyncState]):
    model = CanarySyncState

    async def get_for_connector(
        self, *, organization_id: str, connector_id: str
    ) -> CanarySyncState | None:
        stmt = select(CanarySyncState).where(
            *self._scoped_where(organization_id),
            CanarySyncState.connector_id == connector_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_for_update(
        self, *, organization_id: str, connector_id: str
    ) -> CanarySyncState | None:
        stmt = (
            select(CanarySyncState)
            .where(
                *self._scoped_where(organization_id),
                CanarySyncState.connector_id == connector_id,
            )
            .with_for_update()
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_due(self, *, organization_id: str, limit: int = 50) -> list[CanarySyncState]:
        stmt = (
            select(CanarySyncState)
            .where(
                *self._scoped_where(organization_id),
                CanarySyncState.enabled.is_(True),
                CanarySyncState.paused.is_(False),
            )
            .order_by(CanarySyncState.last_attempt_at.asc())
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class CanaryHealthRecordRepository(BaseRepository[CanaryHealthRecord]):
    model = CanaryHealthRecord

    async def latest(self, *, organization_id: str, connector_id: str) -> CanaryHealthRecord | None:
        stmt = (
            select(CanaryHealthRecord)
            .where(
                *self._scoped_where(organization_id),
                CanaryHealthRecord.connector_id == connector_id,
            )
            .order_by(CanaryHealthRecord.checked_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_recent(
        self, *, organization_id: str, connector_id: str, limit: int = 50
    ) -> list[CanaryHealthRecord]:
        stmt = (
            select(CanaryHealthRecord)
            .where(
                *self._scoped_where(organization_id),
                CanaryHealthRecord.connector_id == connector_id,
            )
            .order_by(CanaryHealthRecord.checked_at.desc())
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class CanaryLiveSessionRepository(BaseRepository[CanaryLiveSession]):
    model = CanaryLiveSession

    async def get_for_connector(
        self, *, organization_id: str, connector_id: str
    ) -> CanaryLiveSession | None:
        stmt = select(CanaryLiveSession).where(
            *self._scoped_where(organization_id),
            CanaryLiveSession.connector_id == connector_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()


class CanaryMappingEventRepository(BaseRepository[CanaryMappingEvent]):
    model = CanaryMappingEvent

    async def list_for_tag(
        self,
        *,
        organization_id: str,
        tag_id: str,
        limit: int = 50,
    ) -> list[CanaryMappingEvent]:
        stmt = (
            select(CanaryMappingEvent)
            .where(
                *self._scoped_where(organization_id),
                CanaryMappingEvent.canary_tag_id == tag_id,
            )
            .order_by(CanaryMappingEvent.created_at.desc())
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def create(
        self,
        *,
        organization_id: str,
        connector_id: str,
        canary_tag_id: str,
        previous_machine_id: str | None,
        new_machine_id: str | None,
        previous_line_id: str | None,
        new_line_id: str | None,
        source: str,
        actor_user_id: str | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> CanaryMappingEvent:
        return await self.add(
            CanaryMappingEvent(
                organization_id=organization_id,
                connector_id=connector_id,
                canary_tag_id=canary_tag_id,
                previous_machine_id=previous_machine_id,
                new_machine_id=new_machine_id,
                previous_line_id=previous_line_id,
                new_line_id=new_line_id,
                source=source,
                actor_user_id=actor_user_id,
                metadata_json=metadata_json or {},
            )
        )


def freshness_state(
    last_source_at: datetime | None,
    *,
    delayed_after_seconds: int,
    stale_after_seconds: int,
    now: datetime,
) -> str:
    if last_source_at is None:
        return "MISSING"
    age = max(0.0, (now - last_source_at).total_seconds())
    if age <= delayed_after_seconds:
        return "LIVE"
    if age <= stale_after_seconds:
        return "DELAYED"
    return "STALE"
