"""Layer 04 connector platform tests: CSV, webhook, dedupe, retry, quarantine."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.base import (
    ConnectorCapability,
    ConnectorDefinition,
    ConnectorRegistry,
    RawRecord,
)
from app.connectors.bootstrap import build_connector_registry
from app.connectors.config import ConnectorConfigBase
from app.core.config import Settings
from app.models.auth import AuthSession
from app.models.enums import (
    ConnectorDeliveryStatus,
    ConnectorQuarantineStatus,
    ConnectorRunType,
    ConnectorType,
    MembershipStatus,
)
from app.models.membership import OrganizationMembership
from app.repositories.base import utcnow
from app.repositories.identity import UserRoleRepository
from app.repositories.ingestion import ConnectorDeliveryRepository
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.user import UserRepository
from app.schemas.integration import ConnectorCreate
from app.security import create_access_token, create_refresh_token, hash_token
from app.services.connectors import ConnectorService
from app.services.ingestion import ConnectorIngestionService
from app.services.permissions import ensure_default_roles


async def _headers(
    db_session: AsyncSession, settings: Settings, user_id: str, org_id: str
):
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


async def _seed(db_session: AsyncSession, slug: str = "connector-org"):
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


def test_registry_exposes_operational_and_prepared_connectors() -> None:
    registry = build_connector_registry()
    assert registry.require("csv").operational is True
    assert registry.require("webhook").operational is True
    assert registry.require("email").operational is False
    assert registry.require("email").supports_polling is True
    assert "whatsapp_business" in registry.keys()
    assert registry.require("canary").operational is False
    assert ConnectorCapability.RECEIVE in registry.require("webhook").capabilities


async def test_credentials_are_encrypted_and_not_exposed(
    db_session: AsyncSession, settings: Settings
) -> None:
    org, _ = await _seed(db_session, "credential-org")
    service = ConnectorService(db_session, settings=settings)
    connector = await service.create_connector(
        organization_id=org.id,
        payload=ConnectorCreate(
            name="Mail intake",
            connector_type=ConnectorType.EMAIL,
            credentials={"username": "operator", "password": "very-secret-password"},
        ),
    )
    assert connector.credentials_encrypted
    assert "very-secret-password" not in connector.credentials_encrypted
    assert connector.has_credentials is True
    context = service.build_context(connector)
    assert context.credentials["password"] == "very-secret-password"
    read = service.to_read(connector)
    assert "credentials" not in read.model_dump()
    assert read.has_credentials is True


async def test_csv_upload_deduplicates_and_creates_work_items(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "csv-org")
    headers = await _headers(db_session, settings, user.id, org.id)

    created = client.post(
        "/api/v1/connectors",
        headers=headers,
        json={"name": "Operations CSV", "connector_type": "csv"},
    )
    assert created.status_code == 201, created.text
    connector = created.json()
    assert connector["has_credentials"] is False
    assert "credentials" not in connector
    connector_id = connector["id"]

    connected = client.post(f"/api/v1/connectors/{connector_id}/connect", headers=headers)
    assert connected.status_code == 200, connected.text
    assert connected.json()["status"] == "active"

    csv_data = (
        b"id,title,description,occurred_at,priority,category\n"
        b"row-1,Pump vibration,High vibration on line 3,2026-12-05T09:00:00Z,high,maintenance\n"
        b"row-2,Missing certificate,Alloy batch A-1842,2026-12-05T10:00:00Z,urgent,compliance\n"
    )
    uploaded = client.post(
        f"/api/v1/connectors/{connector_id}/csv",
        headers=headers,
        files={"file": ("work.csv", csv_data, "text/csv")},
    )
    assert uploaded.status_code == 202, uploaded.text
    result = uploaded.json()
    assert result["records_ingested"] == 2
    assert result["records_duplicate"] == 0
    assert result["status"] == "succeeded"

    duplicate = client.post(
        f"/api/v1/connectors/{connector_id}/csv",
        headers=headers,
        files={"file": ("work.csv", csv_data, "text/csv")},
    )
    assert duplicate.status_code == 202, duplicate.text
    assert duplicate.json()["records_ingested"] == 0
    assert duplicate.json()["records_duplicate"] == 2

    work_items = client.get("/api/v1/work-items", headers=headers)
    assert work_items.status_code == 200
    assert {item["source_record_id"] for item in work_items.json()} == {"row-1", "row-2"}

    events = client.get("/api/v1/source-events?source=csv", headers=headers)
    assert events.status_code == 200
    assert len(events.json()) == 2

    health = client.get(f"/api/v1/connectors/{connector_id}/health", headers=headers)
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

    runs = client.get(f"/api/v1/connectors/{connector_id}/runs", headers=headers)
    assert runs.status_code == 200
    assert len(runs.json()) == 2
    assert {run["records_ingested"] for run in runs.json()} == {0, 2}

    deliveries = client.get(f"/api/v1/connectors/{connector_id}/deliveries", headers=headers)
    assert deliveries.status_code == 200
    assert len(deliveries.json()) == 2
    assert {item["status"] for item in deliveries.json()} == {"ingested"}

    audit = client.get(
        f"/api/v1/audit-events?entity_type=connector&entity_id={connector_id}",
        headers=headers,
    )
    assert audit.status_code == 200
    actions = {event["action"] for event in audit.json()}
    assert {"connector.created", "connector.connected", "connector.run.completed"} <= actions

    other_org, other_user = await _seed(db_session, "csv-other")
    other_headers = await _headers(db_session, settings, other_user.id, other_org.id)
    assert (
        client.get(f"/api/v1/connectors/{connector_id}", headers=other_headers).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/connectors/{connector_id}/csv",
            headers=other_headers,
            files={"file": ("work.csv", csv_data, "text/csv")},
        ).status_code
        == 404
    )


async def test_csv_invalid_rows_are_quarantined_and_discarded(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "quarantine-org")
    headers = await _headers(db_session, settings, user.id, org.id)
    created = client.post(
        "/api/v1/connectors",
        headers=headers,
        json={"name": "Quarantine CSV", "connector_type": "csv"},
    )
    connector_id = created.json()["id"]
    client.post(f"/api/v1/connectors/{connector_id}/connect", headers=headers)

    csv_data = (
        b"id,title,occurred_at\n"
        b"good-1,Valid record,2026-12-05T09:00:00Z\n"
        b"bad-2,,2026-12-05T10:00:00Z\n"
    )
    response = client.post(
        f"/api/v1/connectors/{connector_id}/csv",
        headers=headers,
        files={"file": ("mixed.csv", csv_data, "text/csv")},
    )
    assert response.status_code == 202, response.text
    assert response.json()["records_ingested"] == 1
    assert response.json()["records_quarantined"] == 1

    quarantine = client.get(f"/api/v1/connectors/{connector_id}/quarantine", headers=headers)
    assert quarantine.status_code == 200
    records = quarantine.json()
    assert len(records) == 1
    record = records[0]
    assert record["status"] == "open"
    assert "title" in record["error_message"]

    retried = client.post(
        f"/api/v1/connectors/{connector_id}/quarantine/{record['id']}/retry",
        headers=headers,
    )
    assert retried.status_code == 202, retried.text
    assert retried.json()["records_quarantined"] == 1

    discarded = client.post(
        f"/api/v1/connectors/{connector_id}/quarantine/{record['id']}/discard",
        headers=headers,
        json={"note": "Bad source row"},
    )
    assert discarded.status_code == 200, discarded.text
    assert discarded.json()["status"] == "discarded"


async def test_webhook_signature_dedup_and_tenant_isolation(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "webhook-org")
    headers = await _headers(db_session, settings, user.id, org.id)
    secret = "a-very-long-webhook-secret-12345"
    created = client.post(
        "/api/v1/connectors",
        headers=headers,
        json={
            "name": "Factory webhook",
            "connector_type": "webhook",
            "webhook_secret": secret,
        },
    )
    assert created.status_code == 201, created.text
    connector = created.json()
    assert connector["has_webhook_secret"] is True
    assert "webhook_secret" not in connector
    assert connector["webhook_path"].startswith("/api/v1/webhooks/")
    connector_id = connector["id"]
    assert (
        client.post(f"/api/v1/connectors/{connector_id}/connect", headers=headers).status_code
        == 200
    )

    payload = {
        "id": "evt-100",
        "title": "Line 2 stopped",
        "description": "Operator reported a jam",
        "occurred_at": "2026-12-05T09:30:00Z",
        "priority": "high",
    }
    body = json.dumps(payload).encode()
    timestamp = str(int(time.time()))
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    webhook_headers = {
        "Content-Type": "application/json",
        "X-Humisense-Signature": f"sha256={signature}",
        "X-Humisense-Timestamp": timestamp,
    }
    webhook_path = connector["webhook_path"]

    accepted = client.post(webhook_path, content=body, headers=webhook_headers)
    assert accepted.status_code == 202, accepted.text
    assert accepted.json()["records_ingested"] == 1

    duplicate = client.post(webhook_path, content=body, headers=webhook_headers)
    assert duplicate.status_code == 202, duplicate.text
    assert duplicate.json()["records_duplicate"] == 1

    missing = client.post(webhook_path, content=body, headers={"Content-Type": "application/json"})
    assert missing.status_code == 401

    invalid = client.post(
        webhook_path,
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Humisense-Signature": "sha256=deadbeef",
            "X-Humisense-Timestamp": timestamp,
        },
    )
    assert invalid.status_code == 401

    stale = client.post(
        webhook_path,
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Humisense-Signature": f"sha256={signature}",
            "X-Humisense-Timestamp": str(int(time.time()) - 10000),
        },
    )
    assert stale.status_code == 401

    assert (
        client.post(
            "/api/v1/webhooks/not-a-real-key", content=body, headers=webhook_headers
        ).status_code
        == 404
    )
    assert client.get("/api/v1/connectors", headers=headers).status_code == 200
    assert client.get("/api/v1/connectors").status_code == 401


class _FlakyConnector(ConnectorDefinition):
    key = "flaky"
    connector_type = ConnectorType.OTHER
    display_name = "Flaky test connector"
    description = "Test-only connector that fails transiently."
    operational = True
    capabilities = frozenset({ConnectorCapability.RECEIVE})
    config_model = ConnectorConfigBase

    def normalize(self, context, raw):
        raise RuntimeError("upstream timeout")


async def test_retry_backoff_then_quarantine(
    db_session: AsyncSession, settings: Settings
) -> None:
    org, _ = await _seed(db_session, "retry-org")
    registry = ConnectorRegistry()
    registry.register(_FlakyConnector())
    service = ConnectorService(db_session, settings=settings, registry=registry)
    connector = await service.create_connector(
        organization_id=org.id,
        payload=ConnectorCreate(name="Flaky", connector_type=ConnectorType.OTHER),
    )
    await service.connect(organization_id=org.id, connector_id=connector.id)
    ingestion = ConnectorIngestionService(db_session, settings=settings, registry=registry)
    raw = RawRecord(payload={"id": "retry-1", "title": "Will retry"})
    first = await ingestion.ingest_records(
        connector=connector,
        definition=registry.require("flaky"),
        records=[raw],
        run_type=ConnectorRunType.WEBHOOK,
    )
    assert first.records_failed == 1

    delivery = (
        await ConnectorDeliveryRepository(db_session).list_for_connector(
            organization_id=org.id, connector_id=connector.id
        )
    )[0]
    assert delivery.status is ConnectorDeliveryStatus.FAILED
    assert delivery.next_retry_at is not None

    delivery.next_retry_at = utcnow() - timedelta(seconds=1)
    await db_session.flush()
    assert await ingestion.retry_due(limit=10) == 1
    assert delivery.attempts == 2

    delivery.next_retry_at = utcnow() - timedelta(seconds=1)
    await db_session.flush()
    assert await ingestion.retry_due(limit=10) == 1
    assert delivery.status is ConnectorDeliveryStatus.QUARANTINED
    quarantines = await ingestion.quarantines.list_for_connector(
        organization_id=org.id, connector_id=connector.id
    )
    assert len(quarantines) == 1
    assert quarantines[0].status is ConnectorQuarantineStatus.OPEN


async def test_prepared_connector_connect_returns_not_implemented(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "prepared-org")
    headers = await _headers(db_session, settings, user.id, org.id)
    created = client.post(
        "/api/v1/connectors",
        headers=headers,
        json={"name": "Email", "connector_type": "email"},
    )
    connector_id = created.json()["id"]
    connected = client.post(f"/api/v1/connectors/{connector_id}/connect", headers=headers)
    assert connected.status_code == 501
    health = client.get(f"/api/v1/connectors/{connector_id}/health", headers=headers)
    assert health.status_code == 200
    assert health.json()["status"] == "not_configured"
    assert health.json()["operational"] is False


async def test_csv_config_and_media_validation(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "validation-org")
    headers = await _headers(db_session, settings, user.id, org.id)
    invalid_config = client.post(
        "/api/v1/connectors",
        headers=headers,
        json={"name": "Bad CSV", "connector_type": "csv", "config": {"unknown": True}},
    )
    assert invalid_config.status_code == 400

    created = client.post(
        "/api/v1/connectors",
        headers=headers,
        json={"name": "CSV", "connector_type": "csv"},
    )
    connector_id = created.json()["id"]
    client.post(f"/api/v1/connectors/{connector_id}/connect", headers=headers)
    wrong_type = client.post(
        f"/api/v1/connectors/{connector_id}/csv",
        headers=headers,
        files={"file": ("work.json", b"{}", "application/json")},
    )
    assert wrong_type.status_code == 415
