"""Layer 05 Canary integration API tests against real MySQL."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.auth import AuthSession
from app.models.enums import MembershipStatus
from app.models.industrial import SensorReading
from app.models.membership import OrganizationMembership
from app.repositories.base import utcnow
from app.repositories.identity import UserRoleRepository
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.user import UserRepository
from app.security import create_access_token, create_refresh_token, hash_token
from app.services.permissions import ensure_default_roles


async def _seed(db_session: AsyncSession, slug: str):
    org = await OrganizationRepository(db_session).create(name=slug, slug=slug)
    user = await UserRepository(db_session).create(
        organization_id=org.id,
        email=f"owner@{slug}.test",
        hashed_password="hash",
    )
    await MembershipRepository(db_session).add(
        OrganizationMembership(
            organization_id=org.id, user_id=user.id, status=MembershipStatus.ACTIVE
        )
    )
    roles = await ensure_default_roles(db_session, organization_id=org.id)
    await UserRoleRepository(db_session).assign(
        organization_id=org.id, user_id=user.id, role_id=roles["owner"].id
    )
    await db_session.commit()
    return org, user


async def _headers(db_session: AsyncSession, settings: Settings, user_id: str, org_id: str):
    session = AuthSession(
        user_id=user_id,
        organization_id=org_id,
        family_id=str(uuid.uuid4()),
        refresh_token_hash=hash_token(create_refresh_token()),
        expires_at=utcnow() + timedelta(minutes=30),
    )
    db_session.add(session)
    await db_session.commit()
    token = create_access_token(
        subject=user_id,
        organization_id=org_id,
        roles=[],
        session_id=session.id,
        settings=settings,
    )
    return {"Authorization": f"Bearer {token}"}


async def test_canary_simulated_end_to_end(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "canary-e2e")
    headers = await _headers(db_session, settings, user.id, org.id)

    created = client.post(
        "/api/v1/canary/connections",
        headers=headers,
        json={
            "name": "Plant historian",
            "site_id": "plant-a",
            "view": "Humisense Demo Plant",
            "path": "HumisenseDemo",
            "auth_method": "anonymous",
            "simulation": True,
            "simulation_scenario": "mixed",
            "historical_window_hours": 2,
            "live_enabled": True,
        },
    )
    assert created.status_code == 201, created.text
    connector = created.json()
    assert connector["simulated"] is True
    assert connector["has_credentials"] is False
    connector_id = connector["id"]

    tested = client.post(f"/api/v1/canary/connections/{connector_id}/test", headers=headers)
    assert tested.status_code == 200, tested.text
    assert tested.json()["authenticated"] is True
    assert tested.json()["licensed"] is True
    assert tested.json()["simulated"] is True

    discovered = client.post(f"/api/v1/canary/connections/{connector_id}/discover", headers=headers)
    assert discovered.status_code == 200, discovered.text
    discovery = discovered.json()
    assert len(discovery["tags"]) >= 10
    assert discovery["simulated"] is True

    listed = client.get(
        f"/api/v1/canary/connections/{connector_id}/tags?limit=100", headers=headers
    )
    assert listed.status_code == 200, listed.text
    tags = listed.json()["items"]
    assert len(tags) == len(discovery["tags"])
    assert all(tag["is_selected"] is False for tag in tags)

    selected = client.post(
        f"/api/v1/canary/connections/{connector_id}/tags/select",
        headers=headers,
        json={
            "source_tag_ids": discovery["tags"],
            "selected": True,
            "monitoring_enabled": True,
        },
    )
    assert selected.status_code == 200, selected.text
    assert selected.json()["updated"] == len(discovery["tags"])

    end = datetime.now(UTC)
    start = end - timedelta(hours=1)
    synced = client.post(
        f"/api/v1/canary/connections/{connector_id}/sync/run",
        headers=headers,
        params={"start_time": start.isoformat(), "end_time": end.isoformat()},
    )
    assert synced.status_code == 202, synced.text
    first = synced.json()
    assert first["status"] in {"succeeded", "partial"}
    assert first["records_ingested"] > 0
    assert first["simulated"] is True

    second = client.post(
        f"/api/v1/canary/connections/{connector_id}/sync/run",
        headers=headers,
        params={"start_time": start.isoformat(), "end_time": end.isoformat()},
    )
    assert second.status_code == 202, second.text
    assert second.json()["records_ingested"] == 0
    assert second.json()["records_duplicate"] > 0

    count = (
        await db_session.execute(
            select(func.count())
            .select_from(SensorReading)
            .where(SensorReading.organization_id == org.id)
        )
    ).scalar_one()
    assert count > 0
    sample = (
        await db_session.execute(
            select(SensorReading).where(SensorReading.organization_id == org.id).limit(1)
        )
    ).scalar_one()
    assert sample.data_origin == "SIMULATED"
    assert sample.source == "canary-simulated"
    assert sample.source_reading_id

    latest = client.post(
        f"/api/v1/canary/connections/{connector_id}/latest",
        headers=headers,
        json={"tags": discovery["tags"][:3]},
    )
    assert latest.status_code == 200, latest.text
    assert latest.json()["data"]
    assert latest.json()["simulated"] is True

    preview = client.post(
        f"/api/v1/canary/connections/{connector_id}/preview",
        headers=headers,
        json={
            "tags": discovery["tags"][:2],
            "start_time": start.isoformat(),
            "end_time": end.isoformat(),
            "max_size": 50,
        },
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["data"]

    live = client.post(
        f"/api/v1/canary/connections/{connector_id}/live/start",
        headers=headers,
        json={"tags": discovery["tags"][:2], "mode": "AllValues"},
    )
    assert live.status_code == 200, live.text
    assert live.json()["data"]
    polled = client.post(f"/api/v1/canary/connections/{connector_id}/live/poll", headers=headers)
    assert polled.status_code == 200, polled.text
    stopped = client.post(f"/api/v1/canary/connections/{connector_id}/live/stop", headers=headers)
    assert stopped.status_code == 204, stopped.text

    overview = client.get("/api/v1/canary/overview", headers=headers)
    assert overview.status_code == 200, overview.text
    payload = overview.json()
    assert payload["total_tags"] == len(discovery["tags"])
    assert payload["selected_tags"] == len(discovery["tags"])
    assert any("simulated" in warning.lower() for warning in payload["warnings"])

    assets = client.get(f"/api/v1/canary/connections/{connector_id}/assets", headers=headers)
    assert assets.status_code == 200, assets.text
    assert assets.json()


async def test_canary_connection_is_tenant_isolated(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    first_org, first_user = await _seed(db_session, "canary-tenant-a")
    first_headers = await _headers(db_session, settings, first_user.id, first_org.id)
    created = client.post(
        "/api/v1/canary/connections",
        headers=first_headers,
        json={
            "name": "Tenant A historian",
            "auth_method": "anonymous",
            "simulation": True,
            "simulation_scenario": "normal",
        },
    )
    assert created.status_code == 201, created.text
    connector_id = created.json()["id"]

    second_org, second_user = await _seed(db_session, "canary-tenant-b")
    second_headers = await _headers(db_session, settings, second_user.id, second_org.id)
    denied = client.get(f"/api/v1/canary/connections/{connector_id}", headers=second_headers)
    assert denied.status_code == 404, denied.text
    assert denied.json()["error"]["code"] == "not_found"
    denied_sync = client.post(
        f"/api/v1/canary/connections/{connector_id}/sync/run", headers=second_headers
    )
    assert denied_sync.status_code == 404


async def test_canary_missing_quality_is_not_stored_as_zero_and_mapping_is_tenant_scoped(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    from app.models.industrial import Machine, ProductionLine

    org, user = await _seed(db_session, "canary-missing")
    headers = await _headers(db_session, settings, user.id, org.id)
    created = client.post(
        "/api/v1/canary/connections",
        headers=headers,
        json={
            "name": "Missing-data historian",
            "view": "Humisense Demo Plant",
            "path": "HumisenseDemo",
            "auth_method": "anonymous",
            "simulation": True,
            "simulation_scenario": "missing",
        },
    )
    assert created.status_code == 201, created.text
    connector_id = created.json()["id"]
    discovered = client.post(f"/api/v1/canary/connections/{connector_id}/discover", headers=headers)
    assert discovered.status_code == 200, discovered.text
    tag_names = discovered.json()["tags"]
    selected = client.post(
        f"/api/v1/canary/connections/{connector_id}/tags/select",
        headers=headers,
        json={"source_tag_ids": tag_names, "selected": True, "monitoring_enabled": True},
    )
    assert selected.status_code == 200, selected.text
    end = datetime.now(UTC)
    start = end - timedelta(hours=1)
    synced = client.post(
        f"/api/v1/canary/connections/{connector_id}/sync/run",
        headers=headers,
        params={"start_time": start.isoformat(), "end_time": end.isoformat()},
    )
    assert synced.status_code == 202, synced.text
    result = synced.json()
    assert result["records_missing"] > 0
    assert result["records_ingested"] + result["records_missing"] == result["records_received"]
    stored_missing = (
        await db_session.execute(
            select(func.count())
            .select_from(SensorReading)
            .where(
                SensorReading.organization_id == org.id,
                SensorReading.source_quality_category == "MISSING",
            )
        )
    ).scalar_one()
    assert stored_missing == 0

    line = ProductionLine(
        organization_id=org.id, code="LINE-A", name="Line A", status="active", is_active=True
    )
    db_session.add(line)
    await db_session.flush()
    machine = Machine(
        organization_id=org.id,
        production_line_id=line.id,
        code="M-100",
        name="Mixer 100",
        machine_type="mixer",
        status="running",
    )
    db_session.add(machine)
    await db_session.commit()

    tags = client.get(f"/api/v1/canary/connections/{connector_id}/tags?limit=5", headers=headers)
    assert tags.status_code == 200, tags.text
    tag = tags.json()["items"][0]
    mapped = client.patch(
        f"/api/v1/canary/connections/{connector_id}/tags/{tag['id']}/mapping",
        headers=headers,
        json={"machine_id": machine.id, "monitoring_enabled": True},
    )
    assert mapped.status_code == 200, mapped.text
    assert mapped.json()["machine_id"] == machine.id
    assert mapped.json()["production_line_id"] == line.id
    assert mapped.json()["mapping_source"] == "manual"

    other_org, other_user = await _seed(db_session, "canary-missing-other")
    other_headers = await _headers(db_session, settings, other_user.id, other_org.id)
    other_line = ProductionLine(
        organization_id=other_org.id,
        code="LINE-B",
        name="Line B",
        status="active",
        is_active=True,
    )
    db_session.add(other_line)
    await db_session.flush()
    other_machine = Machine(
        organization_id=other_org.id,
        production_line_id=other_line.id,
        code="M-200",
        name="Mixer 200",
        machine_type="mixer",
        status="running",
    )
    db_session.add(other_machine)
    await db_session.commit()
    denied = client.patch(
        f"/api/v1/canary/connections/{connector_id}/tags/{tag['id']}/mapping",
        headers=other_headers,
        json={"machine_id": other_machine.id},
    )
    assert denied.status_code == 404
