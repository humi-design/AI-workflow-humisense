"""Layer 13 production intelligence tests against real MySQL."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.copilot import CopilotInvestigation
from app.models.enums import (
    MachineStatus,
    ProductionLineStatus,
    ReadingQuality,
    TagDataType,
)
from app.models.industrial import IndustrialTag, Machine, ProductionLine, SensorReading
from app.models.ml import MLFinding
from app.repositories.base import utcnow
from app.repositories.industrial import (
    IndustrialTagRepository,
    MachineRepository,
    ProductionLineRepository,
    SensorReadingRepository,
)
from tests.test_api_work import _headers, _seed


async def _seed_production(db_session: AsyncSession, slug: str = "production"):
    org, user, _, employee = await _seed(db_session, slug)
    line = await ProductionLineRepository(db_session).add(
        ProductionLine(
            organization_id=org.id,
            code="LINE-1",
            name="Assembly line 1",
            site="Plant A",
            status=ProductionLineStatus.ACTIVE,
        )
    )
    machine = await MachineRepository(db_session).add(
        Machine(
            organization_id=org.id,
            production_line_id=line.id,
            code="PRESS-1",
            name="Press 1",
            machine_type="press",
            status=MachineStatus.RUNNING,
        )
    )
    tag_specs = [
        ("count", "Production count", "parts", {"production_metric": "production_count"}),
        ("temp", "Bearing temperature", "degC", {"production_metric": "temperature"}),
        ("press", "Hydraulic pressure", "bar", {"production_metric": "pressure"}),
        ("current", "Motor current", "A", {"production_metric": "motor_current"}),
        ("vibration", "Vibration RMS", "mm/s", {"production_metric": "vibration"}),
        ("cycle", "Cycle time", "s", {"production_metric": "cycle_time"}),
    ]
    tags: dict[str, IndustrialTag] = {}
    for key, name, unit, metadata in tag_specs:
        metadata = {**metadata, "stale_after_seconds": 7200}
        tags[key] = await IndustrialTagRepository(db_session).add(
            IndustrialTag(
                organization_id=org.id,
                machine_id=machine.id,
                production_line_id=line.id,
                tag_key=key,
                name=name,
                data_type=TagDataType.NUMERIC,
                unit=unit,
                is_active=True,
                metadata_json=metadata,
            )
        )
    now = utcnow()
    readings = [
        ("count", 90.0, now - timedelta(hours=3)),
        ("count", 100.0, now - timedelta(hours=1)),
        ("count", 160.0, now - timedelta(minutes=30)),
        ("temp", 70.0, now - timedelta(hours=1)),
        ("temp", 80.0, now - timedelta(minutes=30)),
        ("press", 4.5, now - timedelta(minutes=30)),
        ("current", 12.0, now - timedelta(minutes=30)),
        ("vibration", 1.2, now - timedelta(minutes=30)),
        ("cycle", 30.0, now - timedelta(minutes=30)),
    ]
    for index, (key, value, recorded_at) in enumerate(readings):
        await SensorReadingRepository(db_session).add(
            SensorReading(
                organization_id=org.id,
                tag_id=tags[key].id,
                value_float=value,
                quality=ReadingQuality.GOOD,
                recorded_at=recorded_at,
                source="test",
                source_reading_id=f"{key}-{index}",
            )
        )
    db_session.add(
        MLFinding(
            organization_id=org.id,
            machine_id=machine.id,
            tag_id=tags["vibration"].id,
            sensor_name="Vibration RMS",
            finding_type="zscore_spike",
            severity="high",
            score=4.2,
            evidence_json={"baseline": 0.8},
            model_name="robust-zscore",
            model_version="1",
            detected_at=now - timedelta(minutes=20),
            confidence_note="The latest vibration value is above the robust baseline.",
            limitations="Advisory only; confirm with a physical inspection.",
            status="open",
            dedupe_key=f"finding-{slug}",
        )
    )
    await db_session.commit()
    return org, user, employee, line, machine, tags


async def test_dashboard_machine_monitoring_and_trends(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _employee, line, machine, tags = await _seed_production(
        db_session, "production-dashboard"
    )
    headers = await _headers(db_session, settings, user.id, org.id)
    target = client.post(
        "/api/v1/production/targets",
        headers=headers,
        json={
            "production_line_id": line.id,
            "metric_key": "production_count",
            "period": "daily",
            "target_value": 100,
            "unit": "parts",
        },
    )
    assert target.status_code == 201, target.text

    dashboard = client.get("/api/v1/production/dashboard", headers=headers)
    assert dashboard.status_code == 200, dashboard.text
    body = dashboard.json()
    assert body["period_start"] < body["period_end"]
    assert len(body["lines"]) == 1
    line_read = body["lines"][0]
    assert line_read["output"]["value"] == 70
    assert line_read["output"]["target_value"] == 100
    assert line_read["output"]["achievement_percent"] == 70
    assert line_read["utilization"]["status"] == "unavailable"
    assert body["machines"][0]["metrics"]["temperature"]["value"] == 80
    assert body["machines"][0]["metrics"]["pressure"]["value"] == 4.5
    assert body["machines"][0]["metrics"]["motor_current"]["value"] == 12
    assert body["machines"][0]["metrics"]["vibration"]["value"] == 1.2
    assert body["machines"][0]["metrics"]["cycle_time"]["value"] == 30
    assert body["output_trend"]["points"]

    machines = client.get(f"/api/v1/production/machines?machine_id={machine.id}", headers=headers)
    assert machines.status_code == 200
    assert machines.json()[0]["readings"]
    assert machines.json()[0]["data_status"] == "ok"

    trend = client.get(
        "/api/v1/production/trends?granularity=hour&metric=production_count",
        headers=headers,
    )
    assert trend.status_code == 200, trend.text
    assert trend.json()["series"][0]["points"]
    assert sum(point["value"] or 0 for point in trend.json()["series"][0]["points"]) == 70

    health = client.get("/api/v1/production/health", headers=headers)
    assert health.status_code == 200
    assert health.json()["tag_count"] == len(tags)
    assert health.json()["readings_last_hour"] >= 1


async def test_alerts_workflow_and_tenant_isolation(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, employee, _line, machine, tags = await _seed_production(
        db_session, "production-alerts"
    )
    headers = await _headers(db_session, settings, user.id, org.id)
    rule = client.post(
        "/api/v1/production/alerts/rules",
        headers=headers,
        json={
            "key": "bearing-temp-high",
            "name": "Bearing temperature high",
            "condition_type": "above",
            "tag_id": tags["temp"].id,
            "threshold_value": 75,
            "severity": "high",
        },
    )
    assert rule.status_code == 201, rule.text
    assert rule.json()["key"] == "bearing-temp-high"

    evaluated = client.post("/api/v1/production/alerts/evaluate", headers=headers)
    assert evaluated.status_code == 200, evaluated.text
    body = evaluated.json()
    assert body["created"] >= 2
    types = {item["alert_type"] for item in body["alerts"]}
    assert "threshold" in types
    assert "ml_anomaly" in types
    alert = next(item for item in body["alerts"] if item["alert_type"] == "threshold")
    assert alert["machine_name"] == "Press 1"
    assert alert["observed_value"] == 80

    acknowledged = client.post(
        f"/api/v1/production/alerts/{alert['id']}/acknowledge", headers=headers
    )
    assert acknowledged.status_code == 200, acknowledged.text
    assert acknowledged.json()["status"] == "acknowledged"

    assigned = client.post(
        f"/api/v1/production/alerts/{alert['id']}/assign",
        headers=headers,
        json={"employee_id": employee.id},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["assigned_employee_id"] == employee.id

    investigation = CopilotInvestigation(
        organization_id=org.id,
        user_id=user.id,
        asset_id=machine.id,
        question="Why did bearing temperature rise?",
        intent="anomaly_investigation",
        status="completed",
        summary="Temperature rose with load; confirm lubrication.",
        limitations=["Advisory only."],
    )
    db_session.add(investigation)
    await db_session.commit()
    linked = client.post(
        f"/api/v1/production/alerts/{alert['id']}/link-investigation",
        headers=headers,
        json={"investigation_id": investigation.id},
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["copilot_investigation_id"] == investigation.id

    task = client.post(
        f"/api/v1/production/alerts/{alert['id']}/maintenance-task",
        headers=headers,
        json={"title": "Inspect press 1 bearing"},
    )
    assert task.status_code == 201, task.text
    assert task.json()["category"] == "maintenance"

    resolved = client.post(
        f"/api/v1/production/alerts/{alert['id']}/resolve",
        headers=headers,
        json={"resolution_note": "Bearing inspected and lubricated."},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["maintenance_task_id"] == task.json()["id"]

    listed = client.get(f"/api/v1/production/alerts?machine_id={machine.id}", headers=headers)
    assert listed.status_code == 200
    assert any(item["id"] == alert["id"] for item in listed.json())

    other_org, other_user, _, _ = await _seed(db_session, "production-other")
    other_headers = await _headers(db_session, settings, other_user.id, other_org.id)
    assert (
        client.post(
            f"/api/v1/production/alerts/{alert['id']}/acknowledge", headers=other_headers
        ).status_code
        == 404
    )
    assert client.get("/api/v1/production/alerts", headers=other_headers).json() == []


async def test_downtime_reports_and_validation(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _employee, line, machine, _tags = await _seed_production(
        db_session, "production-reports"
    )
    headers = await _headers(db_session, settings, user.id, org.id)
    now = utcnow()
    downtime = client.post(
        "/api/v1/production/downtime",
        headers=headers,
        json={
            "production_line_id": line.id,
            "machine_id": machine.id,
            "started_at": (now - timedelta(minutes=45)).isoformat(),
            "ended_at": (now - timedelta(minutes=15)).isoformat(),
            "reason_code": "bearing",
            "reason": "Bearing inspection",
            "source": "manual",
            "is_reliable": True,
        },
    )
    assert downtime.status_code == 201, downtime.text

    dashboard = client.get("/api/v1/production/dashboard", headers=headers)
    assert dashboard.status_code == 200
    line_read = dashboard.json()["lines"][0]
    assert line_read["downtime"]["value"] == 30
    assert line_read["utilization"]["status"] == "ok"

    report = client.post(
        "/api/v1/production/reports",
        headers=headers,
        json={
            "report_type": "downtime",
            "period_start": (now - timedelta(hours=2)).isoformat(),
            "period_end": now.isoformat(),
            "production_line_id": line.id,
        },
    )
    assert report.status_code == 201, report.text
    body = report.json()
    assert body["payload_json"]["downtime_minutes"] == 30
    assert body["payload_json"]["reliable_event_count"] == 1

    daily = client.post(
        "/api/v1/production/reports",
        headers=headers,
        json={
            "report_type": "daily_production",
            "period_start": (now - timedelta(hours=2)).isoformat(),
            "period_end": now.isoformat(),
            "production_line_id": line.id,
        },
    )
    assert daily.status_code == 201, daily.text
    assert daily.json()["payload_json"]["lines"][0]["output"]["value"] == 70

    listed = client.get("/api/v1/production/reports", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) >= 2
    detail = client.get(f"/api/v1/production/reports/{body['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["id"] == body["id"]

    investigation = CopilotInvestigation(
        organization_id=org.id,
        user_id=user.id,
        asset_id=machine.id,
        question="What caused the downtime?",
        intent="downtime_investigation",
        status="completed",
        summary="The bearing inspection explains the downtime.",
        limitations=["Advisory only."],
    )
    db_session.add(investigation)
    await db_session.commit()
    summary = client.post(
        "/api/v1/production/reports",
        headers=headers,
        json={
            "report_type": "investigation_summary",
            "period_start": (now - timedelta(hours=2)).isoformat(),
            "period_end": now.isoformat(),
            "investigation_id": investigation.id,
        },
    )
    assert summary.status_code == 201, summary.text
    assert summary.json()["payload_json"]["investigation"]["id"] == investigation.id

    invalid = client.post(
        "/api/v1/production/alerts/rules",
        headers=headers,
        json={
            "key": "bad-rule",
            "name": "Bad rule",
            "condition_type": "outside_range",
        },
    )
    assert invalid.status_code == 422

    invalid_target = client.post(
        "/api/v1/production/targets",
        headers=headers,
        json={"metric_key": "production_count", "target_value": 10},
    )
    assert invalid_target.status_code == 422
