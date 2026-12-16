"""Layer 08 Unified Inbox tests against real MySQL."""

from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.collaboration import Document
from app.models.copilot import CopilotInvestigation
from app.models.enums import AnomalySeverity, WorkItemPriority
from app.models.industrial import Anomaly
from app.repositories.base import utcnow
from app.services.inbox import InboxService
from tests.test_api_work import _headers, _seed


async def _seed_inbox(db_session: AsyncSession, slug: str):
    org, user, approver, employee = await _seed(db_session, slug)
    employee.user_id = user.id
    await db_session.commit()
    return org, user, approver, employee


def _create_item(
    client: TestClient,
    headers: dict[str, str],
    *,
    title: str,
    source: str = "email",
    source_record_id: str | None = None,
    priority: str = "normal",
    assigned_employee_id: str | None = None,
    due_at: str | None = None,
) -> dict:
    payload: dict[str, object] = {
        "title": title,
        "source": source,
        "source_record_id": source_record_id or f"INBOX-{uuid.uuid4().hex[:10]}",
        "priority": priority,
        "category": "Operations",
    }
    if assigned_employee_id:
        payload["assigned_employee_id"] = assigned_employee_id
    if due_at:
        payload["due_at"] = due_at
    response = client.post("/api/v1/inbox/items", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


async def test_inbox_lists_all_sources_and_categories(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, employee = await _seed_inbox(db_session, f"inbox-list-{uuid.uuid4().hex[:6]}")
    headers = await _headers(db_session, settings, user.id, org.id)

    work = _create_item(
        client,
        headers,
        title="Bearing temperature alarm",
        source="email",
        priority="high",
        assigned_employee_id=employee.id,
    )

    task = client.post(
        "/api/v1/tasks",
        headers=headers,
        json={"title": "Investigate bearing temperature", "assigned_employee_id": employee.id},
    )
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]
    for status in ("classified", "assigned", "ai_working"):
        response = client.patch(
            f"/api/v1/tasks/{task_id}/status",
            headers=headers,
            json={"status": status},
        )
        assert response.status_code == 200, response.text

    anomaly = Anomaly(
        organization_id=org.id,
        anomaly_type="temperature_drift",
        severity=AnomalySeverity.HIGH,
        priority=WorkItemPriority.URGENT,
        detected_at=utcnow(),
        assigned_employee_id=employee.id,
        description="Temperature is drifting above the control limit.",
    )
    document = Document(
        organization_id=org.id,
        title="Calibration procedure",
        document_type="procedure",
        source="upload",
        metadata_json={"uploaded_by_user_id": user.id},
    )
    investigation = CopilotInvestigation(
        organization_id=org.id,
        user_id=user.id,
        question="Why is the press vibrating?",
        intent="anomaly",
        status="completed",
        summary="Vibration increased after the tool change.",
    )
    db_session.add_all([anomaly, document, investigation])
    await db_session.commit()

    response = client.get("/api/v1/inbox/items?limit=50", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] >= 5
    item_types = {item["item_type"] for item in body["items"]}
    assert {"work_item", "task", "anomaly", "document", "copilot_investigation"} <= item_types
    assert body["counts"]["all"] == body["total"]

    my_tasks = client.get("/api/v1/inbox/items?category=my_tasks&limit=50", headers=headers)
    assert my_tasks.status_code == 200, my_tasks.text
    assert all(item["assigned_employee_id"] == employee.id for item in my_tasks.json()["items"])
    assert any(item["item_type"] == "work_item" for item in my_tasks.json()["items"])

    industrial = client.get(
        "/api/v1/inbox/items?category=industrial_alerts&limit=50", headers=headers
    )
    assert industrial.status_code == 200, industrial.text
    assert any(item["item_type"] == "anomaly" for item in industrial.json()["items"])

    ai_working = client.get("/api/v1/inbox/items?category=ai_working&limit=50", headers=headers)
    assert ai_working.status_code == 200, ai_working.text
    assert any(item["item_type"] == "task" for item in ai_working.json()["items"])

    search = client.get("/api/v1/inbox/items?q=bearing&limit=50", headers=headers)
    assert search.status_code == 200, search.text
    assert search.json()["total"] >= 1
    assert all("bearing" in item["title"].lower() for item in search.json()["items"])

    source_filtered = client.get("/api/v1/inbox/items?source=email&limit=50", headers=headers)
    assert source_filtered.status_code == 200, source_filtered.text
    assert all(item["source"] == "email" for item in source_filtered.json()["items"])

    paged = client.get("/api/v1/inbox/items?limit=2&offset=0", headers=headers)
    assert paged.status_code == 200, paged.text
    assert len(paged.json()["items"]) == 2
    assert paged.json()["total"] >= 5

    detail = client.get(f"/api/v1/inbox/items/work_item/{work['item_id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["item"]["item_id"] == work["item_id"]
    assert "allowed_statuses" in detail.json()

    poll = client.get("/api/v1/inbox/poll", headers=headers)
    assert poll.status_code == 200, poll.text
    assert poll.json()["revision"]
    assert poll.json()["counts"]["all"] >= 5


async def test_inbox_assignment_status_comments_and_audit(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, employee = await _seed_inbox(db_session, f"inbox-actions-{uuid.uuid4().hex[:6]}")
    headers = await _headers(db_session, settings, user.id, org.id)
    other_org, other_user, _, _ = await _seed(db_session, f"inbox-other-{uuid.uuid4().hex[:6]}")
    other_headers = await _headers(db_session, settings, other_user.id, other_org.id)

    item = _create_item(
        client,
        headers,
        title="Assign and resolve this work",
        priority="urgent",
        source_record_id="DUP-1",
    )

    duplicate = client.post(
        "/api/v1/inbox/items",
        headers=headers,
        json={
            "title": "Duplicate",
            "source": "email",
            "source_record_id": "DUP-1",
        },
    )
    assert duplicate.status_code == 409

    assigned = client.patch(
        f"/api/v1/inbox/items/work_item/{item['item_id']}/assignment",
        headers=headers,
        json={"assigned_employee_id": employee.id},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["assigned_employee_id"] == employee.id
    assert assigned.json()["assigned_employee_name"] == "Ada Operator"

    priority = client.patch(
        f"/api/v1/inbox/items/work_item/{item['item_id']}/priority",
        headers=headers,
        json={"priority": "high"},
    )
    assert priority.status_code == 200, priority.text
    assert priority.json()["priority"] == "high"

    triaged = client.patch(
        f"/api/v1/inbox/items/work_item/{item['item_id']}/status",
        headers=headers,
        json={"status": "triaged"},
    )
    assert triaged.status_code == 200, triaged.text
    in_progress = client.patch(
        f"/api/v1/inbox/items/work_item/{item['item_id']}/status",
        headers=headers,
        json={"status": "in_progress"},
    )
    assert in_progress.status_code == 200, in_progress.text

    comment = client.post(
        f"/api/v1/inbox/items/work_item/{item['item_id']}/comments",
        headers=headers,
        json={"body": "Please attach the last 30 readings."},
    )
    assert comment.status_code == 201, comment.text
    assert comment.json()["body"].startswith("Please attach")

    resolved = client.post(
        f"/api/v1/inbox/items/work_item/{item['item_id']}/resolve",
        headers=headers,
        json={"note": "Readings reviewed and station calibrated."},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "completed"
    assert "completed" in resolved.json()["categories"]

    reopened = client.post(
        f"/api/v1/inbox/items/work_item/{item['item_id']}/reopen",
        headers=headers,
        json={"note": "New drift observed."},
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["status"] == "new"

    detail = client.get(f"/api/v1/inbox/items/work_item/{item['item_id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert len(detail.json()["comments"]) == 1
    actions = {event["action"] for event in detail.json()["audit_events"]}
    assert "inbox.item_assigned" in actions
    assert "inbox.priority_changed" in actions
    assert "inbox.item_resolved" in actions
    assert "inbox.item_reopened" in actions
    assert "inbox.comment_added" in actions

    cross_tenant = client.get(
        f"/api/v1/inbox/items/work_item/{item['item_id']}", headers=other_headers
    )
    assert cross_tenant.status_code == 404

    cross_mutation = client.patch(
        f"/api/v1/inbox/items/work_item/{item['item_id']}/assignment",
        headers=other_headers,
        json={"assigned_employee_id": employee.id},
    )
    assert cross_mutation.status_code == 404

    other_list = client.get("/api/v1/inbox/items", headers=other_headers)
    assert other_list.status_code == 200
    assert other_list.json()["total"] == 0

    verify = client.get("/api/v1/audit-events/verify", headers=headers)
    assert verify.status_code == 200, verify.text
    assert verify.json()["valid"] is True


async def test_inbox_ai_execution_and_approval_integration(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, approver, employee = await _seed_inbox(
        db_session, f"inbox-ai-{uuid.uuid4().hex[:6]}"
    )
    headers = await _headers(db_session, settings, user.id, org.id)
    approver_headers = await _headers(db_session, settings, approver.id, org.id)

    task_response = client.post(
        "/api/v1/tasks",
        headers=headers,
        json={
            "title": "Investigate vibration",
            "assigned_employee_id": employee.id,
            "ai_required": True,
        },
    )
    assert task_response.status_code == 201, task_response.text
    task_id = task_response.json()["id"]

    for status in ("classified", "assigned", "ai_working"):
        response = client.patch(
            f"/api/v1/tasks/{task_id}/status",
            headers=headers,
            json={"status": status},
        )
        assert response.status_code == 200, response.text

    execution = client.post(
        f"/api/v1/tasks/{task_id}/ai-executions",
        headers=headers,
        json={"provider": "anthropic", "model": "claude-test"},
    )
    assert execution.status_code == 201, execution.text
    execution_id = execution.json()["id"]

    completed = client.patch(
        f"/api/v1/ai-executions/{execution_id}/complete",
        headers=headers,
        json={"status": "succeeded", "output_summary": "Replace the bearing."},
    )
    assert completed.status_code == 200, completed.text

    ai_completed = client.get("/api/v1/inbox/items?category=ai_completed&limit=50", headers=headers)
    assert ai_completed.status_code == 200, ai_completed.text
    task_item = next(item for item in ai_completed.json()["items"] if item["item_type"] == "task")
    assert task_item["latest_ai_execution_id"] == execution_id
    assert task_item["ai_status"] == "ai_completed"

    approval = client.post(
        f"/api/v1/tasks/{task_id}/approvals",
        headers=headers,
        json={
            "proposed_action": "replace_bearing",
            "target_type": "maintenance_order",
            "target_id": "MO-1",
            "change_summary": "Replace the bearing before the next shift.",
        },
    )
    assert approval.status_code == 201, approval.text
    approval_id = approval.json()["id"]

    awaiting = client.get(
        "/api/v1/inbox/items?category=awaiting_approval&limit=50", headers=headers
    )
    assert awaiting.status_code == 200, awaiting.text
    awaiting_item = next(item for item in awaiting.json()["items"] if item["item_type"] == "task")
    assert awaiting_item["approval_id"] == approval_id
    assert awaiting_item["approval_status"] == "pending"

    detail = client.get(f"/api/v1/inbox/items/task/{task_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert len(detail.json()["ai_executions"]) == 1
    assert len(detail.json()["approvals"]) == 1
    assert detail.json()["approvals"][0]["status"] == "pending"

    self_decision = client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        headers=headers,
        json={"status": "approved"},
    )
    assert self_decision.status_code == 403

    decided = client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        headers=approver_headers,
        json={"status": "approved", "decision_note": "Approved by maintenance lead."},
    )
    assert decided.status_code == 200, decided.text

    approved_item = client.get(f"/api/v1/inbox/items/task/{task_id}", headers=headers)
    assert approved_item.status_code == 200, approved_item.text
    assert approved_item.json()["item"]["status"] == "approved"
    assert approved_item.json()["approvals"][0]["status"] == "approved"

    notifications = client.get("/api/v1/notifications?limit=100", headers=approver_headers)
    assert notifications.status_code == 200, notifications.text
    assert any(
        item["notification_type"] == "inbox_approval_requested" for item in notifications.json()
    )


async def test_inbox_notifications_and_overdue_dedupe(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, employee = await _seed_inbox(db_session, f"inbox-notify-{uuid.uuid4().hex[:6]}")
    headers = await _headers(db_session, settings, user.id, org.id)

    _create_item(
        client,
        headers,
        title="Urgent unassigned work",
        priority="urgent",
        source_record_id="NOTIFY-1",
    )
    notifications = client.get("/api/v1/notifications?limit=100", headers=headers)
    assert notifications.status_code == 200, notifications.text
    assert any(
        item["notification_type"] == "inbox_high_priority_work" for item in notifications.json()
    )

    assigned = _create_item(
        client,
        headers,
        title="Assigned work",
        assigned_employee_id=employee.id,
        due_at=(utcnow() - timedelta(hours=1)).isoformat(),
    )
    assignment_notifications = client.get("/api/v1/notifications?limit=100", headers=headers)
    assert any(
        item["notification_type"] == "inbox_work_assigned"
        for item in assignment_notifications.json()
    )

    from app.services.operations import NotificationService

    service = NotificationService(db_session)
    await service.notify_overdue(
        organization_id=org.id,
        item_type="work_item",
        item_id=assigned["item_id"],
        title="Assigned work",
        due_at=utcnow() - timedelta(hours=1),
        assigned_employee_id=employee.id,
        created_by_user_id=user.id,
    )
    await service.notify_overdue(
        organization_id=org.id,
        item_type="work_item",
        item_id=assigned["item_id"],
        title="Assigned work",
        due_at=utcnow() - timedelta(hours=1),
        assigned_employee_id=employee.id,
        created_by_user_id=user.id,
    )
    await db_session.commit()

    overdue = client.get("/api/v1/notifications?limit=100", headers=headers)
    assert overdue.status_code == 200, overdue.text
    assert sum(1 for item in overdue.json() if item["notification_type"] == "inbox_overdue") == 1


async def test_inbox_respects_industrial_and_copilot_permissions(
    db_session: AsyncSession,
) -> None:
    org, user, _, _ = await _seed_inbox(db_session, f"inbox-perm-{uuid.uuid4().hex[:6]}")
    db_session.add_all(
        [
            Anomaly(
                organization_id=org.id,
                anomaly_type="pressure_spike",
                severity=AnomalySeverity.HIGH,
                detected_at=utcnow(),
            ),
            CopilotInvestigation(
                organization_id=org.id,
                user_id=user.id,
                question="Why did pressure spike?",
                intent="anomaly",
                status="completed",
                summary="Pressure rose after the valve change.",
            ),
        ]
    )
    await db_session.commit()

    service = InboxService(db_session)
    work_only = await service._load_context(
        organization_id=org.id,
        user_id=user.id,
        permissions={"work.read"},
    )
    assert work_only.anomalies == []
    assert work_only.investigations == []

    full = await service._load_context(
        organization_id=org.id,
        user_id=user.id,
        permissions={"work.read", "industrial.read", "copilot.read"},
    )
    assert len(full.anomalies) == 1
    assert len(full.investigations) == 1
