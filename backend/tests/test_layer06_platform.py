"""Layer 06 integration tests: AI platform, ML, retention, alerts and observability."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.auth import AuthSession
from app.models.enums import MembershipStatus, TagDataType
from app.models.industrial import IndustrialTag, SensorReading
from app.models.membership import OrganizationMembership
from app.models.operations import AuditEvent
from app.repositories.base import utcnow
from app.repositories.identity import UserRoleRepository
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.user import UserRepository
from app.security import create_access_token, create_refresh_token, hash_token
from app.services.operations import AuditService
from app.services.permissions import ensure_default_roles


async def _seed(db_session: AsyncSession, slug: str = "layer06-org"):
    org = await OrganizationRepository(db_session).create(name=slug, slug=slug)
    user = await UserRepository(db_session).create(
        organization_id=org.id, email=f"owner@{slug}.test", hashed_password="hash"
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


async def _headers(
    db_session: AsyncSession, settings: Settings, user_id: str, org_id: str
) -> dict[str, str]:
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


async def test_llm_provider_crud_never_returns_the_key(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "provider-org")
    headers = await _headers(db_session, settings, user.id, org.id)
    created = client.post(
        "/api/v1/ai/providers",
        headers=headers,
        json={"provider": "openai", "model": "gpt-4.1-mini", "api_key": "sk-not-real"},
    )
    assert created.status_code == 201
    body = created.json()
    assert body["has_api_key"] is True
    assert "api_key" not in body
    assert "sk-not-real" not in created.text
    listed = client.get("/api/v1/ai/providers", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    deleted = client.delete(f"/api/v1/ai/providers/{body['id']}", headers=headers)
    assert deleted.status_code == 204


async def test_agent_definition_and_failed_run_are_recorded(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "agent-org")
    headers = await _headers(db_session, settings, user.id, org.id)
    created = client.post(
        "/api/v1/agents",
        headers=headers,
        json={
            "key": "maintenance-triage",
            "name": "Maintenance triage",
            "system_prompt": "Never claim a machine failure without evidence.",
            "allowed_tools": ["summarize_task"],
        },
    )
    assert created.status_code == 201
    agent_id = created.json()["id"]
    run = client.post(
        f"/api/v1/agents/{agent_id}/runs",
        headers=headers,
        json={"input_text": "Summarize the latest vibration signal."},
    )
    assert run.status_code == 201
    assert run.json()["status"] == "failed"
    assert run.json()["error_message"]
    runs = client.get("/api/v1/agents/runs", headers=headers)
    assert runs.status_code == 200
    assert runs.json()[0]["agent_id"] == agent_id


async def test_workflow_records_a_failed_unsupported_step(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "workflow-org")
    headers = await _headers(db_session, settings, user.id, org.id)
    created = client.post(
        "/api/v1/workflows",
        headers=headers,
        json={
            "key": "quality-escalation",
            "name": "Quality escalation",
            "definition": {"steps": [{"key": "first", "kind": "unsupported"}]},
        },
    )
    assert created.status_code == 201
    workflow_id = created.json()["id"]
    run = client.post(
        f"/api/v1/workflows/{workflow_id}/runs",
        headers=headers,
        json={"input": {"note": "test"}},
    )
    assert run.status_code == 201
    assert run.json()["status"] == "failed"
    runs = client.get("/api/v1/workflows/runs", headers=headers)
    assert runs.status_code == 200
    assert runs.json()[0]["workflow_id"] == workflow_id


async def test_ml_training_prediction_and_model_health(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "ml-org")
    headers = await _headers(db_session, settings, user.id, org.id)
    tag = IndustrialTag(
        organization_id=org.id,
        tag_key="vibration",
        name="Vibration",
        data_type=TagDataType.NUMERIC,
        unit="mm/s",
    )
    db_session.add(tag)
    await db_session.flush()
    now = datetime.now(UTC).replace(tzinfo=None)
    for index in range(40):
        db_session.add(
            SensorReading(
                organization_id=org.id,
                tag_id=tag.id,
                value_float=2.0 + (index * 0.01),
                recorded_at=now - timedelta(minutes=40 - index),
            )
        )
    await db_session.commit()

    aggregate = client.get(
        f"/api/v1/industrial-tags/{tag.id}/aggregate",
        headers=headers,
        params={
            "start": (now - timedelta(hours=2)).isoformat(),
            "end": (now + timedelta(minutes=1)).isoformat(),
            "bucket_seconds": 300,
        },
    )
    assert aggregate.status_code == 200, aggregate.text
    assert sum(item["count"] for item in aggregate.json()) == 40

    trained = client.post(
        "/api/v1/ml/models/train",
        headers=headers,
        json={"name": "Vibration baseline", "tag_id": tag.id, "model_type": "statistical_baseline"},
    )
    assert trained.status_code == 201, trained.text
    model = trained.json()
    assert model["status"] == "active"
    assert model["training_row_count"] >= 10

    predicted = client.post(
        f"/api/v1/ml/models/{model['id']}/predict",
        headers=headers,
        json={"values": [2.2, 2.25, 2.3, 9.9], "tag_id": tag.id},
    )
    assert predicted.status_code == 200, predicted.text
    assert predicted.json()["prediction_json"]["is_anomaly"] is True

    health = client.get(f"/api/v1/ml/models/{model['id']}/health", headers=headers)
    assert health.status_code == 200
    assert health.json()["predictions"] >= 1


async def test_retention_policy_and_alert_rules(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "ops-org")
    headers = await _headers(db_session, settings, user.id, org.id)
    policy = client.put(
        "/api/v1/operations/retention/policies",
        headers=headers,
        json={"data_class": "industrial_telemetry", "retention_days": 30},
    )
    assert policy.status_code == 200
    dry_run = client.post(
        "/api/v1/operations/retention/execute?data_class=industrial_telemetry",
        headers=headers,
        json={"dry_run": True, "limit": 100},
    )
    assert dry_run.status_code == 200
    assert dry_run.json()["mode"] == "dry_run"

    rule = client.post(
        "/api/v1/operations/alerts/rules",
        headers=headers,
        json={
            "key": "connector-failures",
            "name": "Connector failures",
            "condition_type": "connector_failures",
            "threshold": 1,
            "channel": "email",
            "recipients": [],
        },
    )
    assert rule.status_code == 201
    evaluated = client.post("/api/v1/operations/alerts/evaluate", headers=headers)
    assert evaluated.status_code == 200
    events = client.get("/api/v1/operations/alerts/events", headers=headers)
    assert events.status_code == 200


async def test_health_operations_and_metrics(client: TestClient) -> None:
    operations = client.get("/api/v1/health/operations")
    assert operations.status_code in {200, 503}
    assert "checks" in operations.json()
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "humisense_http_requests_total" in metrics.text


async def test_ai_platform_resources_are_tenant_isolated(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org_a, user_a = await _seed(db_session, "isolation-a")
    org_b, user_b = await _seed(db_session, "isolation-b")
    headers_a = await _headers(db_session, settings, user_a.id, org_a.id)
    headers_b = await _headers(db_session, settings, user_b.id, org_b.id)

    provider = client.post(
        "/api/v1/ai/providers",
        headers=headers_a,
        json={"provider": "groq", "model": "llama-3.3-70b-versatile"},
    ).json()
    deleted = client.delete(f"/api/v1/ai/providers/{provider['id']}", headers=headers_b)
    assert deleted.status_code == 404

    agent = client.post(
        "/api/v1/agents",
        headers=headers_a,
        json={"key": "tenant-agent", "name": "Tenant agent", "system_prompt": "Read only."},
    ).json()
    assert (
        client.post(
            f"/api/v1/agents/{agent['id']}/runs",
            headers=headers_b,
            json={"input_text": "hello"},
        ).status_code
        == 404
    )

    client.put(
        "/api/v1/operations/retention/policies",
        headers=headers_a,
        json={"data_class": "industrial_telemetry", "retention_days": 30},
    )
    assert client.get("/api/v1/operations/retention/policies", headers=headers_b).json() == []


async def test_audit_chain_verification_detects_tampering(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user = await _seed(db_session, "audit-chain-org")
    headers = await _headers(db_session, settings, user.id, org.id)
    audit = AuditService(db_session)
    await audit.record(
        organization_id=org.id,
        actor_user_id=user.id,
        action="test.audit_probe",
        entity_type="test",
        entity_id="probe-1",
        after={"value": 1},
    )
    await audit.record(
        organization_id=org.id,
        actor_user_id=user.id,
        action="test.audit_probe",
        entity_type="test",
        entity_id="probe-2",
        after={"value": 2},
    )
    await db_session.commit()

    verified = client.get("/api/v1/audit-events/verify", headers=headers)
    assert verified.status_code == 200
    assert verified.json()["valid"] is True
    assert verified.json()["checked"] >= 1

    event = (
        (
            await db_session.execute(
                select(AuditEvent)
                .where(AuditEvent.organization_id == org.id)
                .order_by(AuditEvent.occurred_at, AuditEvent.created_at, AuditEvent.id)
            )
        )
        .scalars()
        .first()
    )
    assert event is not None
    event.after = {"tampered": True}
    await db_session.commit()

    broken = client.get("/api/v1/audit-events/verify", headers=headers)
    assert broken.status_code == 200
    assert broken.json()["valid"] is False
    assert broken.json()["reason"] == "event_hash_mismatch"
