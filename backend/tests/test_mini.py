"""Layer 14 Humisense Mini tests against real MySQL."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.enums import (
    AIExecutionStatus,
    ApprovalStatus,
    ConnectorStatus,
    ConnectorType,
    NotificationStatus,
    TaskStatus,
    WorkItemPriority,
    WorkItemStatus,
)
from app.models.integration import Connector
from app.models.operations import Notification
from app.models.work import AIExecution, Approval, Task, WorkItem
from app.repositories.base import utcnow
from app.repositories.integration import ConnectorRepository
from app.repositories.work import (
    AIExecutionRepository,
    ApprovalRepository,
    TaskRepository,
    WorkItemRepository,
)
from tests.test_api_work import _headers, _seed


async def _seed_mini(db_session: AsyncSession, slug: str = "mini"):
    org, user, _approver, employee = await _seed(db_session, slug)
    employee.user_id = user.id
    await db_session.commit()
    work_items = WorkItemRepository(db_session)
    now = utcnow()
    for index, (source, priority, status) in enumerate(
        [
            ("email", WorkItemPriority.URGENT, WorkItemStatus.NEW),
            ("teams", WorkItemPriority.NORMAL, WorkItemStatus.IN_PROGRESS),
            ("slack", WorkItemPriority.NORMAL, WorkItemStatus.COMPLETED),
            ("whatsapp_business", WorkItemPriority.NORMAL, WorkItemStatus.NEW),
            ("industrial_alert", WorkItemPriority.HIGH, WorkItemStatus.NEW),
        ]
    ):
        await work_items.add(
            WorkItem(
                organization_id=org.id,
                source=source,
                source_record_id=f"{source}-{slug}",
                created_by_user_id=user.id,
                title=f"{source.replace('_', ' ').title()} work",
                description=f"Context for {source}.",
                sender_name="Originating system",
                priority=priority,
                status=status,
                created_at=now - timedelta(minutes=index + 1),
                updated_at=now - timedelta(minutes=index + 1),
            )
        )

    tasks = TaskRepository(db_session)
    executions = AIExecutionRepository(db_session)
    approvals = ApprovalRepository(db_session)

    ai_task = await tasks.add(
        Task(
            organization_id=org.id,
            created_by_user_id=user.id,
            title="Analyze shift variance",
            description="AI workforce analysis.",
            status=TaskStatus.AI_COMPLETED,
            priority=WorkItemPriority.NORMAL,
            ai_required=True,
        )
    )
    await executions.add(
        AIExecution(
            organization_id=org.id,
            task_id=ai_task.id,
            provider="deterministic",
            model="local",
            execution_type="completion",
            status=AIExecutionStatus.SUCCEEDED,
            output_summary="Shift variance analysis completed.",
            completed_at=now,
        )
    )

    approval_task = await tasks.add(
        Task(
            organization_id=org.id,
            created_by_user_id=user.id,
            title="Approve line restart",
            description="Restart the press line after maintenance.",
            status=TaskStatus.AWAITING_APPROVAL,
            priority=WorkItemPriority.HIGH,
            ai_required=True,
        )
    )
    await approvals.add(
        Approval(
            organization_id=org.id,
            task_id=approval_task.id,
            requested_by_user_id=user.id,
            proposed_action="production.line.restart",
            target_type="production_line",
            target_id="line-1",
            change_summary="Restart the line after maintenance.",
            payload={},
            status=ApprovalStatus.PENDING,
        )
    )

    failed_task = await tasks.add(
        Task(
            organization_id=org.id,
            created_by_user_id=user.id,
            title="Draft supplier response",
            description="Draft a response to the supplier.",
            status=TaskStatus.FAILED,
            priority=WorkItemPriority.NORMAL,
            ai_required=True,
        )
    )
    await executions.add(
        AIExecution(
            organization_id=org.id,
            task_id=failed_task.id,
            provider="deterministic",
            model="local",
            execution_type="completion",
            status=AIExecutionStatus.FAILED,
            error_code="provider_error",
            error_message="The model provider was unavailable.",
            completed_at=now,
        )
    )

    db_session.add(
        Notification(
            organization_id=org.id,
            recipient_user_id=user.id,
            notification_type="approval.requested",
            title="Approval requested for line restart",
            body="A pending approval needs your review.",
            entity_type="approval",
            entity_id=approval_task.id,
            status=NotificationStatus.UNREAD,
        )
    )
    await db_session.commit()
    return org, user, employee


async def test_mini_summary_sources_counts_and_tenant_isolation(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, employee = await _seed_mini(db_session, "mini-summary")
    headers = await _headers(db_session, settings, user.id, org.id)

    response = client.get("/api/v1/mini/summary", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["open_count"] == 6
    assert body["resolved_count"] == 1
    assert body["current_employee_id"] == employee.id
    assert body["needs_attention_count"] >= 4
    assert body["awaiting_approval_count"] >= 1
    assert body["production_alert_count"] == 1
    assert body["unread_notification_count"] == 1
    assert body["notification_badge"] >= 1
    assert body["last_updated_at"]
    assert body["revision"]
    source_map = {source["key"]: source for source in body["sources"]}
    assert source_map["all"]["available"] is True
    assert source_map["all"]["count"] == 8
    assert source_map["email"]["available"] is True
    assert source_map["teams"]["available"] is True
    assert source_map["slack"]["available"] is True
    assert source_map["whatsapp"]["available"] is True
    assert source_map["production"]["available"] is True
    assert source_map["ai_workforce"]["available"] is True

    other_org, other_user, _ = await _seed_mini(db_session, "mini-other")
    other_headers = await _headers(db_session, settings, other_user.id, other_org.id)
    other_summary = client.get("/api/v1/mini/summary", headers=other_headers)
    assert other_summary.status_code == 200
    assert other_summary.json()["open_count"] == 6

    other_item = client.get("/api/v1/inbox/items?source_group=email", headers=other_headers).json()[
        "items"
    ][0]
    cross_tenant = client.post(
        f"/api/v1/inbox/items/{other_item['item_type']}/{other_item['item_id']}/resolve",
        headers=headers,
        json={"note": "not allowed"},
    )
    assert cross_tenant.status_code == 404


async def test_mini_source_filters_assign_and_notifications(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, employee = await _seed_mini(db_session, "mini-filter")
    headers = await _headers(db_session, settings, user.id, org.id)

    production = client.get("/api/v1/inbox/items?source_group=production", headers=headers)
    assert production.status_code == 200, production.text
    production_items = production.json()["items"]
    assert len(production_items) == 1
    assert production_items[0]["source"] == "industrial_alert"

    ai_work = client.get("/api/v1/inbox/items?source_group=ai_workforce", headers=headers)
    assert ai_work.status_code == 200
    assert {item["source"] for item in ai_work.json()["items"]} == {"ai_task"}

    email_item = client.get("/api/v1/inbox/items?source_group=email", headers=headers).json()[
        "items"
    ][0]
    assigned = client.patch(
        f"/api/v1/inbox/items/{email_item['item_type']}/{email_item['item_id']}/assignment",
        headers=headers,
        json={"assigned_employee_id": employee.id},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["assigned_employee_id"] == employee.id

    mine = client.get(
        "/api/v1/inbox/items?source_group=email&assigned_employee_id=me", headers=headers
    )
    assert mine.status_code == 200
    assert mine.json()["items"][0]["item_id"] == email_item["item_id"]

    poll = client.get("/api/v1/inbox/poll", headers=headers)
    assert poll.status_code == 200
    assert poll.json()["current_employee_id"] == employee.id
    assert poll.json()["source_counts"]["email"] == 1

    notifications = client.get("/api/v1/mini/notifications", headers=headers)
    assert notifications.status_code == 200, notifications.text
    kinds = {item["kind"] for item in notifications.json()["items"]}
    assert {"approval", "failed_ai", "ai_result", "production_alert", "new_work"} <= kinds
    assert notifications.json()["unread_count"] >= 1


async def test_mini_shows_configured_source_without_current_work(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _approver, _employee = await _seed(db_session, "mini-configured")
    await ConnectorRepository(db_session).add(
        Connector(
            organization_id=org.id,
            name="Operations mailbox",
            connector_type=ConnectorType.EMAIL,
            status=ConnectorStatus.ACTIVE,
            is_active=True,
        )
    )
    await db_session.commit()
    headers = await _headers(db_session, settings, user.id, org.id)

    response = client.get("/api/v1/mini/summary", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["open_count"] == 0
    assert body["resolved_count"] == 0
    source_map = {source["key"]: source for source in body["sources"]}
    assert source_map["all"]["available"] is True
    assert source_map["email"]["available"] is True
    assert source_map["email"]["count"] == 0
    assert source_map["teams"]["available"] is False
    assert source_map["ai_workforce"]["available"] is False
