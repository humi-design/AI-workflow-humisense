"""Authenticated API tests for Layer 02 and tenant isolation."""

from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.auth import AuthSession
from app.models.enums import MembershipStatus
from app.models.membership import OrganizationMembership
from app.repositories.base import utcnow
from app.repositories.identity import UserRoleRepository
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.people import EmployeeRepository
from app.repositories.user import UserRepository
from app.security import create_access_token, create_refresh_token, hash_token
from app.services.operations import NotificationService
from app.services.permissions import ensure_default_roles


async def _seed(db_session: AsyncSession, slug: str = "api-alpha"):
    org = await OrganizationRepository(db_session).create(name=slug, slug=slug)
    user = await UserRepository(db_session).create(
        organization_id=org.id,
        email=f"operator@{slug}.test",
        hashed_password="hash",
    )
    approver = await UserRepository(db_session).create(
        organization_id=org.id,
        email=f"approver@{slug}.test",
        hashed_password="hash",
    )
    employee = await EmployeeRepository(db_session).create(
        organization_id=org.id,
        employee_number="E-100",
        first_name="Ada",
        last_name="Operator",
        email=f"ada@{slug}.test",
    )
    memberships = MembershipRepository(db_session)
    await memberships.add(
        OrganizationMembership(
            organization_id=org.id, user_id=user.id, status=MembershipStatus.ACTIVE
        )
    )
    await memberships.add(
        OrganizationMembership(
            organization_id=org.id, user_id=approver.id, status=MembershipStatus.ACTIVE
        )
    )
    roles = await ensure_default_roles(db_session, organization_id=org.id)
    assignments = UserRoleRepository(db_session)
    await assignments.assign(organization_id=org.id, user_id=user.id, role_id=roles["owner"].id)
    await assignments.assign(
        organization_id=org.id, user_id=approver.id, role_id=roles["approver"].id
    )
    await db_session.commit()
    return org, user, approver, employee


async def _headers(
    db_session: AsyncSession,
    settings: Settings,
    user_id: str,
    org_id: str,
    role_slug: str | None = None,
):
    if role_slug is not None:
        roles = await ensure_default_roles(db_session, organization_id=org_id)
        role = roles.get(role_slug)
        if role is None:
            raise AssertionError(f"Missing test role {role_slug}")
        await UserRoleRepository(db_session).assign(
            organization_id=org_id, user_id=user_id, role_id=role.id
        )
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


def test_core_routes_require_a_verified_token(client: TestClient) -> None:
    response = client.get("/api/v1/work-items")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"

    spoofed = client.get(
        "/api/v1/work-items",
        headers={"X-Organization-Id": "org-from-header", "X-Tenant-ID": "org-from-header"},
    )
    assert spoofed.status_code == 401


async def test_work_item_crud_and_cross_tenant_isolation(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org_a, user_a, _, _ = await _seed(db_session, "api-one")
    org_b, user_b, _, _ = await _seed(db_session, "api-two")
    headers_a = await _headers(db_session, settings, user_a.id, org_a.id)
    headers_b = await _headers(db_session, settings, user_b.id, org_b.id)

    created = client.post(
        "/api/v1/work-items",
        headers=headers_a,
        json={
            "source": "email",
            "source_record_id": "MSG-API-1",
            "title": "Bearing temperature",
            "description": "Temperature is climbing",
            "priority": "high",
            "category": "maintenance",
        },
    )
    assert created.status_code == 201, created.text
    work_item = created.json()
    assert work_item["organization_id"] == org_a.id

    # The same source record can exist in another tenant.
    created_b = client.post(
        "/api/v1/work-items",
        headers=headers_b,
        json={
            "source": "email",
            "source_record_id": "MSG-API-1",
            "title": "Bearing temperature",
        },
    )
    assert created_b.status_code == 201, created_b.text
    assert created_b.json()["organization_id"] == org_b.id

    duplicate = client.post(
        "/api/v1/work-items",
        headers=headers_a,
        json={
            "source": "email",
            "source_record_id": "MSG-API-1",
            "title": "Bearing temperature",
        },
    )
    assert duplicate.status_code == 409

    cross_tenant = client.get(f"/api/v1/work-items/{work_item['id']}", headers=headers_b)
    assert cross_tenant.status_code == 404

    listed_a = client.get("/api/v1/work-items", headers=headers_a)
    assert listed_a.status_code == 200
    assert [item["id"] for item in listed_a.json()] == [work_item["id"]]

    # A spoofed tenant header cannot override the signed token.
    spoofed = client.post(
        "/api/v1/work-items",
        headers={**headers_a, "X-Organization-Id": org_b.id, "X-Tenant-ID": org_b.id},
        json={
            "source": "email",
            "source_record_id": "MSG-SPOOF",
            "title": "Must stay in tenant A",
        },
    )
    assert spoofed.status_code == 201
    assert spoofed.json()["organization_id"] == org_a.id

    deleted = client.delete(f"/api/v1/work-items/{work_item['id']}", headers=headers_a)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/work-items/{work_item['id']}", headers=headers_a).status_code == 404


async def test_task_lifecycle_and_ai_execution_api(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, employee = await _seed(db_session, "api-task")
    headers = await _headers(db_session, settings, user.id, org.id)

    created = client.post(
        "/api/v1/tasks",
        headers=headers,
        json={
            "title": "Investigate vibration",
            "assigned_employee_id": employee.id,
            "ai_required": True,
        },
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["status"] == "new"

    invalid = client.patch(
        f"/api/v1/tasks/{task['id']}/status",
        headers=headers,
        json={"status": "completed"},
    )
    assert invalid.status_code == 409

    for status in ("classified", "assigned"):
        transitioned = client.patch(
            f"/api/v1/tasks/{task['id']}/status",
            headers=headers,
            json={"status": status},
        )
        assert transitioned.status_code == 200, transitioned.text

    started = client.post(
        f"/api/v1/tasks/{task['id']}/ai-executions",
        headers=headers,
        json={"provider": "anthropic", "model": "claude-test"},
    )
    assert started.status_code == 201, started.text
    execution = started.json()
    assert execution["status"] == "running"
    assert execution["task_id"] == task["id"]

    completed = client.patch(
        f"/api/v1/ai-executions/{execution['id']}/complete",
        headers=headers,
        json={
            "status": "succeeded",
            "output_summary": "Bearing replacement required",
            "prompt_tokens": 100,
            "completion_tokens": 25,
        },
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "succeeded"

    task_after = client.get(f"/api/v1/tasks/{task['id']}", headers=headers)
    assert task_after.json()["status"] == "ai_completed"


async def test_approval_api_tracks_requester_decider_and_results(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, requester, approver, _ = await _seed(db_session, "api-approval")
    requester_headers = await _headers(db_session, settings, requester.id, org.id)
    approver_headers = await _headers(db_session, settings, approver.id, org.id)

    task = client.post(
        "/api/v1/tasks",
        headers=requester_headers,
        json={"title": "Send maintenance order", "requires_approval": True},
    ).json()
    for status in ("classified", "assigned", "ai_working", "ai_completed"):
        response = client.patch(
            f"/api/v1/tasks/{task['id']}/status",
            headers=requester_headers,
            json={"status": status},
        )
        assert response.status_code == 200, response.text

    approval_response = client.post(
        f"/api/v1/tasks/{task['id']}/approvals",
        headers=requester_headers,
        json={
            "proposed_action": "create_purchase_order",
            "target_type": "erp.purchase_order",
            "target_id": "PO-200",
            "change_summary": "Order one bearing",
            "payload": {"sku": "BRG-42"},
        },
    )
    assert approval_response.status_code == 201, approval_response.text
    approval = approval_response.json()
    assert approval["requested_by_user_id"] == requester.id
    assert approval["status"] == "pending"

    self_decision = client.post(
        f"/api/v1/approvals/{approval['id']}/decision",
        headers=requester_headers,
        json={"status": "approved", "decision_note": "Self-approved"},
    )
    assert self_decision.status_code == 403, self_decision.text

    decided = client.post(
        f"/api/v1/approvals/{approval['id']}/decision",
        headers=approver_headers,
        json={"status": "approved", "decision_note": "Approved"},
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["decided_by_user_id"] == approver.id
    assert decided.json()["decided_at"] is not None

    result = client.post(
        f"/api/v1/approvals/{approval['id']}/result",
        headers=approver_headers,
        json={
            "execution_result": {"erp_order_id": "PO-200"},
            "verification_result": {"verified": True},
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["execution_result"] == {"erp_order_id": "PO-200"}
    assert result.json()["verification_result"] == {"verified": True}

    task_after = client.get(f"/api/v1/tasks/{task['id']}", headers=requester_headers)
    assert task_after.json()["status"] == "approved"


async def test_source_event_api_is_idempotent_and_creates_work_item(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, _ = await _seed(db_session, "api-source")
    headers = await _headers(db_session, settings, user.id, org.id)

    event_payload = {
        "source": "email",
        "source_record_id": "MAIL-900",
        "event_type": "message.received",
        "occurred_at": "2026-12-03T08:00:00Z",
        "payload": {"subject": "Line 3 stopped"},
    }
    first = client.post("/api/v1/source-events", headers=headers, json=event_payload)
    second = client.post("/api/v1/source-events", headers=headers, json=event_payload)
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["id"] == second.json()["id"]

    work_item = client.post(
        f"/api/v1/source-events/{first.json()['id']}/work-item",
        headers=headers,
        json={"title": "Line 3 stopped", "category": "production"},
    )
    assert work_item.status_code == 201, work_item.text
    assert work_item.json()["source_event_id"] == first.json()["id"]

    refreshed = client.get(f"/api/v1/source-events/{first.json()['id']}", headers=headers)
    assert refreshed.json()["processed_at"] is not None


async def test_conversation_api_appends_ordered_messages(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, _ = await _seed(db_session, "api-chat")
    headers = await _headers(db_session, settings, user.id, org.id)

    conversation = client.post(
        "/api/v1/conversations",
        headers=headers,
        json={"title": "Pump triage", "channel": "internal"},
    )
    assert conversation.status_code == 201, conversation.text
    conversation_id = conversation.json()["id"]

    for content in ("Vibration is high", "Inspect the bearing"):
        response = client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers=headers,
            json={"role": "user", "content": content},
        )
        assert response.status_code == 201, response.text

    messages = client.get(f"/api/v1/conversations/{conversation_id}/messages", headers=headers)
    assert messages.status_code == 200
    assert [item["sequence"] for item in messages.json()] == [1, 2]


async def test_industrial_api_records_asset_telemetry_and_anomaly(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, _ = await _seed(db_session, "api-plant")
    headers = await _headers(db_session, settings, user.id, org.id)

    line = client.post(
        "/api/v1/production-lines",
        headers=headers,
        json={"code": "LINE-API", "name": "Assembly"},
    )
    assert line.status_code == 201, line.text
    machine = client.post(
        "/api/v1/machines",
        headers=headers,
        json={
            "code": "PRESS-API",
            "name": "Press",
            "machine_type": "hydraulic",
            "production_line_id": line.json()["id"],
        },
    )
    assert machine.status_code == 201, machine.text
    tag = client.post(
        "/api/v1/industrial-tags",
        headers=headers,
        json={
            "tag_key": "press.temperature",
            "name": "Press temperature",
            "data_type": "numeric",
            "machine_id": machine.json()["id"],
            "production_line_id": line.json()["id"],
            "unit": "C",
        },
    )
    assert tag.status_code == 201, tag.text
    reading = client.post(
        "/api/v1/sensor-readings",
        headers=headers,
        json={
            "tag_id": tag.json()["id"],
            "value_float": 81.5,
            "recorded_at": "2026-12-03T11:00:00Z",
        },
    )
    assert reading.status_code == 201, reading.text
    anomaly = client.post(
        "/api/v1/anomalies",
        headers=headers,
        json={
            "anomaly_type": "temperature_threshold",
            "severity": "high",
            "machine_id": machine.json()["id"],
            "tag_id": tag.json()["id"],
            "sensor_reading_id": reading.json()["id"],
            "score": 0.88,
        },
    )
    assert anomaly.status_code == 201, anomaly.text
    assert anomaly.json()["status"] == "open"

    listed = client.get(f"/api/v1/industrial-tags/{tag.json()['id']}/readings", headers=headers)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [reading.json()["id"]]


async def test_notifications_are_scoped_to_the_authenticated_user(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, approver, _ = await _seed(db_session, "api-notify")
    notifications = NotificationService(db_session)
    mine = await notifications.create(
        organization_id=org.id,
        recipient_user_id=user.id,
        notification_type="approval",
        title="Approval requested",
    )
    theirs = await notifications.create(
        organization_id=org.id,
        recipient_user_id=approver.id,
        notification_type="approval",
        title="Approval requested",
    )
    await db_session.commit()

    headers = await _headers(db_session, settings, user.id, org.id)
    listed = client.get("/api/v1/notifications", headers=headers)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [mine.id]

    forbidden = client.patch(
        f"/api/v1/notifications/{theirs.id}",
        headers=headers,
        json={"status": "read"},
    )
    assert forbidden.status_code == 404


async def test_admin_routes_require_permissions(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, _ = await _seed(db_session, "api-admin")
    admin_user = await UserRepository(db_session).create(
        organization_id=org.id,
        email="admin@api-admin.test",
        hashed_password="hash",
    )
    superadmin_user = await UserRepository(db_session).create(
        organization_id=org.id,
        email="superadmin@api-admin.test",
        hashed_password="hash",
    )
    plain_user = await UserRepository(db_session).create(
        organization_id=org.id,
        email="plain@api-admin.test",
        hashed_password="hash",
    )
    memberships = MembershipRepository(db_session)
    await memberships.add(
        OrganizationMembership(
            organization_id=org.id,
            user_id=admin_user.id,
            status=MembershipStatus.ACTIVE,
        )
    )
    await memberships.add(
        OrganizationMembership(
            organization_id=org.id,
            user_id=superadmin_user.id,
            status=MembershipStatus.ACTIVE,
        )
    )
    await memberships.add(
        OrganizationMembership(
            organization_id=org.id,
            user_id=plain_user.id,
            status=MembershipStatus.ACTIVE,
        )
    )
    await db_session.commit()
    plain = await _headers(db_session, settings, plain_user.id, org.id)
    admin = await _headers(db_session, settings, admin_user.id, org.id, role_slug="admin")
    superadmin = await _headers(
        db_session, settings, superadmin_user.id, org.id, role_slug="superadmin"
    )

    assert (
        client.post("/api/v1/roles", headers=plain, json={"name": "Ops", "slug": "ops"}).status_code
        == 403
    )
    assert (
        client.post("/api/v1/roles", headers=admin, json={"name": "Ops", "slug": "ops"}).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/roles",
            headers=admin,
            json={
                "name": "Bad",
                "slug": "bad",
                "permission_codes": ["admin.access"],
            },
        ).status_code
        == 403
    )
    roles = await ensure_default_roles(db_session, organization_id=org.id)
    assert (
        client.post(
            f"/api/v1/users/{admin_user.id}/roles",
            headers=admin,
            json={"role_id": roles["owner"].id},
        ).status_code
        == 403
    )
    owner = await _headers(db_session, settings, user.id, org.id)
    privileged_role = client.post(
        "/api/v1/roles",
        headers=owner,
        json={
            "name": "Platform Ops",
            "slug": "platform-ops",
            "permission_codes": ["admin.access"],
        },
    )
    assert privileged_role.status_code == 201, privileged_role.text
    assert (
        client.post(
            f"/api/v1/users/{admin_user.id}/roles",
            headers=admin,
            json={"role_id": privileged_role.json()["id"]},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/permissions",
            headers=admin,
            json={"code": "plant.read", "name": "Read plant"},
        ).status_code
        == 403
    )
    created = client.post(
        "/api/v1/permissions",
        headers=superadmin,
        json={"code": "plant.read", "name": "Read plant"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["code"] == "plant.read"
