"""Layer 06 ML intelligence tests against real MySQL."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BadRequestError
from app.ml.adapter import IndustrialDataAdapter
from app.ml.artifacts import ArtifactStore
from app.ml.contracts import SensorPoint, SensorSeries
from app.ml.drift import detect_drift
from app.ml.synthetic import generate_dataset
from app.ml.training import TrainingService
from app.models.auth import AuthSession
from app.models.enums import MembershipStatus, TagDataType
from app.models.industrial import IndustrialTag, Machine, ProductionLine, SensorReading
from app.models.membership import OrganizationMembership
from app.models.ml import MLInferenceLog, MLSuppressedFinding, MLTrainingJob
from app.models.operations import AuditEvent
from app.models.platform import MLModel
from app.repositories.base import utcnow
from app.repositories.identity import UserRoleRepository
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.user import UserRepository
from app.security import create_access_token, create_refresh_token, hash_token
from app.services.permissions import ensure_default_roles


async def _seed_org(db_session: AsyncSession, slug: str):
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
    return org, user, roles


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


async def _add_user_with_role(
    db_session: AsyncSession,
    settings: Settings,
    *,
    org_id: str,
    role_id: str,
    label: str,
) -> dict[str, str]:
    user = await UserRepository(db_session).create(
        organization_id=org_id,
        email=f"{label}-{uuid.uuid4().hex[:8]}@{label}.test",
        hashed_password="hash",
    )
    await MembershipRepository(db_session).add(
        OrganizationMembership(
            organization_id=org_id, user_id=user.id, status=MembershipStatus.ACTIVE
        )
    )
    await UserRoleRepository(db_session).assign(
        organization_id=org_id, user_id=user.id, role_id=role_id
    )
    await db_session.commit()
    return await _headers(db_session, settings, user.id, org_id)


async def _seed_sensor(
    db_session: AsyncSession,
    *,
    org_id: str,
    points: int = 120,
    spike: bool = True,
    synthetic: bool = False,
    tag_key: str = "vibration",
) -> tuple[Machine, IndustrialTag]:
    line = ProductionLine(
        organization_id=org_id, code=f"LINE-{uuid.uuid4().hex[:5]}", name="Line", site="Plant A"
    )
    db_session.add(line)
    await db_session.flush()
    machine = Machine(
        organization_id=org_id,
        production_line_id=line.id,
        code=f"M-{uuid.uuid4().hex[:5]}",
        name="Machine",
        machine_type="CNC",
    )
    db_session.add(machine)
    await db_session.flush()
    tag = IndustrialTag(
        organization_id=org_id,
        machine_id=machine.id,
        production_line_id=line.id,
        tag_key=f"{tag_key}-{uuid.uuid4().hex[:5]}",
        name="Vibration",
        data_type=TagDataType.NUMERIC,
        unit="mm/s",
    )
    db_session.add(tag)
    await db_session.flush()
    start = utcnow() - timedelta(minutes=points)
    for index in range(points):
        value = 2.5 + float(np.sin(index / 8.0)) * 0.15
        if spike and index == points - 3:
            value = 12.0
        db_session.add(
            SensorReading(
                organization_id=org_id,
                tag_id=tag.id,
                value_float=value,
                recorded_at=start + timedelta(minutes=index),
                source="ml-synthetic" if synthetic else "canary-simulated",
                data_origin="SIMULATED" if synthetic else "REAL",
            )
        )
    await db_session.commit()
    return machine, tag


async def _add_tag(
    db_session: AsyncSession,
    *,
    org_id: str,
    machine: Machine,
    tag_key: str,
    points: int = 40,
) -> IndustrialTag:
    tag = IndustrialTag(
        organization_id=org_id,
        machine_id=machine.id,
        production_line_id=machine.production_line_id,
        tag_key=f"{tag_key}-{uuid.uuid4().hex[:5]}",
        name=tag_key,
        data_type=TagDataType.NUMERIC,
        unit="C",
    )
    db_session.add(tag)
    await db_session.flush()
    start = utcnow() - timedelta(minutes=points)
    for index in range(points):
        db_session.add(
            SensorReading(
                organization_id=org_id,
                tag_id=tag.id,
                value_float=60 + float(np.sin(index / 5.0)),
                recorded_at=start + timedelta(minutes=index),
                source="canary-simulated",
                data_origin="REAL",
            )
        )
    await db_session.commit()
    return tag


async def _seed_production(db_session: AsyncSession, *, org_id: str, machine: Machine) -> None:
    produced = IndustrialTag(
        organization_id=org_id,
        machine_id=machine.id,
        tag_key=f"ProductionCount-{uuid.uuid4().hex[:5]}",
        name="ProductionCount",
        data_type=TagDataType.NUMERIC,
        unit="units",
        metadata_json={"ml_role": "production"},
    )
    rejected = IndustrialTag(
        organization_id=org_id,
        machine_id=machine.id,
        tag_key=f"Rejects-{uuid.uuid4().hex[:5]}",
        name="Rejects",
        data_type=TagDataType.NUMERIC,
        unit="units",
        metadata_json={"ml_role": "rejection"},
    )
    db_session.add_all([produced, rejected])
    await db_session.flush()
    start = utcnow() - timedelta(hours=48)
    for index in range(48):
        db_session.add(
            SensorReading(
                organization_id=org_id,
                tag_id=produced.id,
                value_float=100 + index,
                recorded_at=start + timedelta(hours=index),
            )
        )
        db_session.add(
            SensorReading(
                organization_id=org_id,
                tag_id=rejected.id,
                value_float=2 + (index % 3),
                recorded_at=start + timedelta(hours=index),
            )
        )
    await db_session.commit()


async def test_assessment_and_quality_reports(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _ = await _seed_org(db_session, f"ml-assess-{uuid.uuid4().hex[:6]}")
    machine, tag = await _seed_sensor(db_session, org_id=org.id)
    headers = await _headers(db_session, settings, user.id, org.id)

    response = client.post(
        "/api/v1/ml/assessment",
        headers=headers,
        json={"machine_id": machine.id, "tag_id": tag.id, "objective": "anomaly"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "suitable"
    assert body["datasets"][0]["assessment"]["profile"]["observation_count"] >= 100

    quality = client.get(f"/api/v1/ml/data-quality/{machine.id}", headers=headers)
    assert quality.status_code == 200, quality.text
    assert quality.json()["items"][0]["tag_id"] == tag.id

    methods = client.post(
        "/api/v1/ml/method-recommendations",
        headers=headers,
        json={"machine_id": machine.id, "tag_id": tag.id, "objective": "anomaly"},
    )
    assert methods.status_code == 200, methods.text
    assert methods.json()["recommendations"][0]["recommended_method"] == "robust_zscore"


async def test_anomaly_inference_finding_log_and_feedback(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _ = await _seed_org(db_session, f"ml-infer-{uuid.uuid4().hex[:6]}")
    machine, tag = await _seed_sensor(db_session, org_id=org.id)
    headers = await _headers(db_session, settings, user.id, org.id)

    response = client.post(
        "/api/v1/ml/inference/anomaly",
        headers=headers,
        json={"machine_id": machine.id, "tag_id": tag.id, "method": "robust_zscore"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["anomaly_count"] >= 1
    assert body["findings"]

    finding_id = body["findings"][0]
    detail = client.get(f"/api/v1/ml/findings/{finding_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["id"] == finding_id
    assert detail.json()["finding_type"] == "anomaly"
    assert detail.json()["limitations"]
    assert "observed" in detail.json()["evidence"]

    log_count = (
        await db_session.execute(
            select(func.count())
            .select_from(MLInferenceLog)
            .where(MLInferenceLog.organization_id == org.id)
        )
    ).scalar_one()
    assert log_count >= 1

    feedback = client.post(
        f"/api/v1/ml/findings/{finding_id}/feedback",
        headers=headers,
        json={"feedback": "useful", "comment": "Investigate spindle."},
    )
    assert feedback.status_code == 200, feedback.text
    acknowledged = client.post(f"/api/v1/ml/findings/{finding_id}/acknowledge", headers=headers)
    assert acknowledged.status_code == 200
    assert acknowledged.json()["status"] == "acknowledged"
    resolved = client.post(f"/api/v1/ml/findings/{finding_id}/resolve", headers=headers)
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"

    summary = client.get("/api/v1/ml/feedback/summary", headers=headers)
    assert summary.status_code == 200
    assert summary.json()["items"][0]["feedback"] == "useful"


async def test_finding_deduplication_and_suppression_counter(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _ = await _seed_org(db_session, f"ml-dedupe-{uuid.uuid4().hex[:6]}")
    machine, tag = await _seed_sensor(db_session, org_id=org.id)
    headers = await _headers(db_session, settings, user.id, org.id)
    payload = {"machine_id": machine.id, "tag_id": tag.id, "method": "robust_zscore"}
    first = client.post("/api/v1/ml/inference/anomaly", headers=headers, json=payload)
    assert first.status_code == 200
    second = client.post("/api/v1/ml/inference/anomaly", headers=headers, json=payload)
    assert second.status_code == 200
    assert second.json()["findings"] == []
    suppressed = (
        await db_session.execute(
            select(func.count())
            .select_from(MLSuppressedFinding)
            .where(MLSuppressedFinding.organization_id == org.id)
        )
    ).scalar_one()
    assert suppressed >= 1


async def test_forecast_is_chronological_and_production_trend(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _ = await _seed_org(db_session, f"ml-forecast-{uuid.uuid4().hex[:6]}")
    machine, tag = await _seed_sensor(db_session, org_id=org.id, points=160, spike=False)
    await _seed_production(db_session, org_id=org.id, machine=machine)
    headers = await _headers(db_session, settings, user.id, org.id)

    response = client.post(
        "/api/v1/ml/inference/forecast",
        headers=headers,
        json={"machine_id": machine.id, "tag_id": tag.id, "horizon": 12},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["evaluation"]["chronological"] is True
    assert len(body["forecast"]) == 12
    assert body["evaluation"]["baseline_metrics"]["mae"] >= 0

    production = client.post(
        "/api/v1/ml/inference/production",
        headers=headers,
        json={"machine_id": machine.id},
    )
    assert production.status_code == 200, production.text
    assert production.json()["status"] == "ok"
    assert production.json()["units_produced_total"] > 0


async def test_classification_returns_not_trained_without_probability(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _ = await _seed_org(db_session, f"ml-classify-{uuid.uuid4().hex[:6]}")
    machine, tag = await _seed_sensor(db_session, org_id=org.id, points=40)
    headers = await _headers(db_session, settings, user.id, org.id)
    response = client.post(
        "/api/v1/ml/inference/classify",
        headers=headers,
        json={"machine_id": machine.id, "tag_id": tag.id},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "not_trained"
    assert response.json()["prediction"] is None
    assert response.json()["probability"] is None


async def test_model_registry_lifecycle_audit_and_rollback(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _ = await _seed_org(db_session, f"ml-registry-{uuid.uuid4().hex[:6]}")
    machine, tag = await _seed_sensor(db_session, org_id=org.id, points=160)
    headers = await _headers(db_session, settings, user.id, org.id)
    name = "vibration-anomaly"

    first = client.post(
        f"/api/v1/ml/models/{name}/train",
        headers=headers,
        json={"model_type": "robust_zscore", "machine_id": machine.id, "tag_id": tag.id},
    )
    assert first.status_code == 202, first.text
    job = await db_session.get(MLTrainingJob, first.json()["job_id"])
    await TrainingService(db_session, settings).execute(job)
    await db_session.commit()

    versions = client.get(f"/api/v1/ml/models/{name}/versions", headers=headers)
    assert versions.status_code == 200
    version_one = versions.json()[0]["version"]
    promoted = client.post(
        f"/api/v1/ml/models/{name}/versions/{version_one}/promote",
        headers=headers,
        json={"target_status": "active"},
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["deployment_status"] == "active"

    second = client.post(
        f"/api/v1/ml/models/{name}/train",
        headers=headers,
        json={"model_type": "ewma", "machine_id": machine.id, "tag_id": tag.id},
    )
    assert second.status_code == 202
    job_two = await db_session.get(MLTrainingJob, second.json()["job_id"])
    await TrainingService(db_session, settings).execute(job_two)
    await db_session.commit()
    versions = client.get(f"/api/v1/ml/models/{name}/versions", headers=headers).json()
    version_two = versions[0]["version"]
    promoted_two = client.post(
        f"/api/v1/ml/models/{name}/versions/{version_two}/promote",
        headers=headers,
        json={"target_status": "active"},
    )
    assert promoted_two.status_code == 200
    versions = client.get(f"/api/v1/ml/models/{name}/versions", headers=headers).json()
    by_version = {item["version"]: item for item in versions}
    assert by_version[version_two]["deployment_status"] == "active"
    assert by_version[version_one]["deployment_status"] == "retired"

    rolled_back = client.post(
        f"/api/v1/ml/models/{name}/versions/{version_one}/rollback", headers=headers
    )
    assert rolled_back.status_code == 200, rolled_back.text
    assert rolled_back.json()["deployment_status"] == "active"

    audits = (
        await db_session.execute(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.organization_id == org.id,
                AuditEvent.action.in_(
                    ("ml.model.registered", "ml.model.promoted", "ml.model.rollback")
                ),
            )
        )
    ).scalar_one()
    assert audits >= 4


async def test_viewer_operator_admin_permissions(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, roles = await _seed_org(db_session, f"ml-roles-{uuid.uuid4().hex[:6]}")
    machine, tag = await _seed_sensor(db_session, org_id=org.id, points=60)
    owner_headers = await _headers(db_session, settings, owner.id, org.id)
    finding = client.post(
        "/api/v1/ml/inference/anomaly",
        headers=owner_headers,
        json={"machine_id": machine.id, "tag_id": tag.id},
    ).json()["findings"][0]

    viewer = await _add_user_with_role(
        db_session, settings, org_id=org.id, role_id=roles["viewer"].id, label="viewer"
    )
    operator = await _add_user_with_role(
        db_session, settings, org_id=org.id, role_id=roles["operator"].id, label="operator"
    )
    admin = await _add_user_with_role(
        db_session, settings, org_id=org.id, role_id=roles["admin"].id, label="admin"
    )

    assert client.get("/api/v1/ml/findings", headers=viewer).status_code == 200
    viewer_feedback = client.post(
        f"/api/v1/ml/findings/{finding}/feedback",
        headers=viewer,
        json={"feedback": "useful"},
    )
    assert viewer_feedback.status_code == 403
    operator_feedback = client.post(
        f"/api/v1/ml/findings/{finding}/feedback",
        headers=operator,
        json={"feedback": "useful"},
    )
    assert operator_feedback.status_code == 200
    operator_train = client.post(
        "/api/v1/ml/models/forbidden/train",
        headers=operator,
        json={"model_type": "robust_zscore", "machine_id": machine.id, "tag_id": tag.id},
    )
    assert operator_train.status_code == 403
    admin_train = client.post(
        "/api/v1/ml/models/allowed/train",
        headers=admin,
        json={"model_type": "robust_zscore", "machine_id": machine.id, "tag_id": tag.id},
    )
    assert admin_train.status_code == 202, admin_train.text


async def test_tenant_isolation_for_findings_and_models(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org_a, user_a, _ = await _seed_org(db_session, f"ml-tenant-a-{uuid.uuid4().hex[:5]}")
    org_b, user_b, _ = await _seed_org(db_session, f"ml-tenant-b-{uuid.uuid4().hex[:5]}")
    machine_a, tag_a = await _seed_sensor(db_session, org_id=org_a.id)
    await _seed_sensor(db_session, org_id=org_b.id, tag_key="temperature")
    headers_a = await _headers(db_session, settings, user_a.id, org_a.id)
    headers_b = await _headers(db_session, settings, user_b.id, org_b.id)
    created = client.post(
        "/api/v1/ml/inference/anomaly",
        headers=headers_a,
        json={"machine_id": machine_a.id, "tag_id": tag_a.id},
    )
    assert created.status_code == 200
    assert client.get("/api/v1/ml/findings", headers=headers_b).json()["total"] == 0
    assert client.get("/api/v1/ml/models", headers=headers_b).json() == []


def test_drift_detects_shift_and_avoids_small_sample_claims() -> None:
    rng = np.random.default_rng(11)
    base = rng.normal(10, 1, 300)
    shifted = rng.normal(15, 1, 300)
    stable = detect_drift(base, base)
    drift = detect_drift(base, shifted)
    small = detect_drift(base[:10], shifted[:10])
    assert stable["drift"] is False
    assert drift["drift"] is True
    assert small["status"] == "insufficient_sample"
    assert small["drift"] is False


def test_synthetic_generator_is_reproducible_and_labelled() -> None:
    first = generate_dataset(seed=7, scenario="mixed", machines=1, sensors=1, hours=8)
    second = generate_dataset(seed=7, scenario="mixed", machines=1, sensors=1, hours=8)
    assert first.sensor_rows == second.sensor_rows
    assert first.production_rows == second.production_rows
    assert first.metadata["synthetic"] is True
    assert "SYNTHETIC" in first.name
    assert first.ground_truth


def test_quality_report_detects_duplicates_gaps_and_stuck_values() -> None:
    start = datetime(2026, 1, 1)
    points = [
        SensorPoint(timestamp=start + timedelta(minutes=index), value=5.0) for index in range(40)
    ]
    points.append(points[-1])
    points[10] = SensorPoint(timestamp=points[10].timestamp, value=5.0)
    series = SensorSeries(
        tag_id="tag",
        tag_key="temperature",
        sensor_name="Temperature",
        machine_id="machine",
        machine_code="M1",
        machine_type="CNC",
        production_line_id=None,
        production_line_code=None,
        site=None,
        unit="C",
        points=points,
    )
    from app.ml.assessment import quality_report

    report = quality_report(series)
    assert report["profile"]["duplicate_percentage"] > 0
    assert report["profile"]["stuck"] is True
    assert "duplicate_timestamps" in report["issues"]
    assert "stuck_sensor" in report["issues"]


def test_artifact_checksum_rejects_tampering(settings: Settings, tmp_path) -> None:
    settings = settings.model_copy(update={"ml_artifact_path": str(tmp_path)})
    store = ArtifactStore(settings)
    artifact = store.save_bytes(
        organization_id="org", model_name="model", version="1", data=b"safe"
    )
    assert store.verify(artifact.path, artifact.checksum_sha256)
    with pytest.raises(BadRequestError):
        store.verify(artifact.path, "0" * 64)


async def test_isolation_forest_training_checksum_and_ml_health(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _ = await _seed_org(db_session, f"ml-iforest-{uuid.uuid4().hex[:6]}")
    machine, tag = await _seed_sensor(db_session, org_id=org.id, points=320)
    headers = await _headers(db_session, settings, user.id, org.id)
    name = "iforest-vibration"

    queued = client.post(
        f"/api/v1/ml/models/{name}/train",
        headers=headers,
        json={"model_type": "isolation_forest", "machine_id": machine.id, "tag_id": tag.id},
    )
    assert queued.status_code == 202, queued.text
    job = await db_session.get(MLTrainingJob, queued.json()["job_id"])
    await TrainingService(db_session, settings).execute(job)
    await db_session.commit()
    versions = client.get(f"/api/v1/ml/models/{name}/versions", headers=headers).json()
    assert versions[0]["artifact_checksum_sha256"]
    version = versions[0]["version"]
    promoted = client.post(
        f"/api/v1/ml/models/{name}/versions/{version}/promote",
        headers=headers,
        json={"target_status": "active"},
    )
    assert promoted.status_code == 200

    inference = client.post(
        "/api/v1/ml/inference/anomaly",
        headers=headers,
        json={
            "machine_id": machine.id,
            "tag_id": tag.id,
            "method": "isolation_forest",
            "model_name": name,
        },
    )
    assert inference.status_code == 200, inference.text
    assert inference.json()["method"] == "isolation_forest"

    registered = (
        await db_session.execute(
            select(MLModel).where(MLModel.organization_id == org.id, MLModel.name == name)
        )
    ).scalar_one()
    artifact_file = Path(settings.ml_artifact_path) / registered.artifact_path
    await asyncio.to_thread(artifact_file.write_bytes, b"tampered")
    tampered = client.post(
        "/api/v1/ml/inference/anomaly",
        headers=headers,
        json={
            "machine_id": machine.id,
            "tag_id": tag.id,
            "method": "isolation_forest",
            "model_name": name,
        },
    )
    assert tampered.status_code == 400

    assessed = client.post(
        "/api/v1/ml/assessment",
        headers=headers,
        json={"machine_id": machine.id, "tag_id": tag.id, "objective": "anomaly"},
    )
    assert assessed.status_code == 200
    health = client.get("/api/v1/ml/health", headers=headers)
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["active_models"] == 1
    overview = client.get("/api/v1/ml/overview", headers=headers)
    assert overview.status_code == 200
    assert overview.json()["sensors_analyzed"] >= 1
    copilot = client.get("/api/v1/ml/copilot/findings", headers=headers)
    assert copilot.status_code == 200
    assert copilot.json()["advisory_only"] is True


async def test_adapter_loads_every_tag_in_a_machine(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, _ = await _seed_org(db_session, f"ml-multitag-{uuid.uuid4().hex[:6]}")
    machine, first = await _seed_sensor(db_session, org_id=org.id, points=40, spike=False)
    second = await _add_tag(db_session, org_id=org.id, machine=machine, tag_key="temperature")

    series = await IndustrialDataAdapter(db_session, settings).load_series(
        organization_id=org.id, machine_id=machine.id
    )
    assert {item.tag_id for item in series} == {first.id, second.id}
    assert all(item.points for item in series)

    headers = await _headers(db_session, settings, owner.id, org.id)
    result = client.post(
        "/api/v1/ml/inference/anomaly",
        headers=headers,
        json={"machine_id": machine.id, "method": "robust_zscore"},
    )
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["sensors_analyzed"] == 2
    assert len(body["results"]) == 2
