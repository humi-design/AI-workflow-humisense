"""Core data architecture tests: schema, lifecycle, isolation and soft delete."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError
from app.database.base import Base
from app.models.enums import (
    AIExecutionStatus,
    AnomalySeverity,
    ApprovalStatus,
    ConnectorType,
    MembershipStatus,
    TaskStatus,
    WorkItemPriority,
    WorkItemStatus,
)
from app.models.identity import Role
from app.models.membership import OrganizationMembership
from app.models.work import WorkItem
from app.repositories.identity import RoleRepository
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.people import DepartmentRepository, EmployeeRepository
from app.repositories.user import UserRepository
from app.repositories.work import AIExecutionRepository, WorkItemRepository
from app.schemas.collaboration import ConversationCreate, MessageCreate
from app.schemas.industrial import (
    AnomalyCreate,
    IndustrialTagCreate,
    MachineCreate,
    ProductionLineCreate,
    RecommendationCreate,
    SensorReadingCreate,
)
from app.schemas.integration import (
    ConnectorCreate,
    SourceEventCreate,
    SourceEventWorkItemCreate,
)
from app.schemas.work import (
    AIExecutionComplete,
    AIExecutionCreate,
    ApprovalCreate,
    ApprovalDecision,
    ApprovalResult,
    TaskCreate,
    WorkItemCreate,
)
from app.services.collaboration import ConversationService
from app.services.industrial import IndustrialService
from app.services.integration import IntegrationService
from app.services.work import AIExecutionService, ApprovalService, TaskService, WorkItemService


async def _org(db_session: AsyncSession, slug: str = "acme"):
    return await OrganizationRepository(db_session).create(name=slug.title(), slug=slug)


async def _user(
    db_session: AsyncSession, org_id: str, email: str = "operator@acme.test"
):
    user = await UserRepository(db_session).create(
        organization_id=org_id, email=email, hashed_password="hash"
    )
    await MembershipRepository(db_session).add(
        OrganizationMembership(
            organization_id=org_id, user_id=user.id, status=MembershipStatus.ACTIVE
        )
    )
    return user


async def _employee(db_session: AsyncSession, org_id: str, number: str = "E-1"):
    return await EmployeeRepository(db_session).create(
        organization_id=org_id,
        employee_number=number,
        first_name="Ada",
        last_name="Engineer",
        email=f"{number.lower()}@acme.test",
    )


async def _work_item(
    db_session: AsyncSession, org_id: str, source_record_id: str = "SRC-1"
) -> WorkItem:
    return await WorkItemService(db_session).create(
        organization_id=org_id,
        payload=WorkItemCreate(
            source="email",
            source_record_id=source_record_id,
            title="Pump vibration alert",
            description="Vibration above threshold on line 3",
            sender_name="Line supervisor",
            priority=WorkItemPriority.HIGH,
            category="maintenance",
        ),
    )


def test_core_tables_are_registered() -> None:
    expected = {
        "organizations",
        "users",
        "roles",
        "permissions",
        "role_permissions",
        "user_roles",
        "departments",
        "employees",
        "connectors",
        "connected_accounts",
        "source_events",
        "work_items",
        "tasks",
        "ai_executions",
        "approvals",
        "conversations",
        "messages",
        "documents",
        "machines",
        "production_lines",
        "industrial_tags",
        "sensor_readings",
        "anomalies",
        "recommendations",
        "audit_events",
        "notifications",
        "knowledge_records",
    }
    assert expected <= set(Base.metadata.tables)


async def test_work_item_source_uniqueness_is_tenant_scoped(
    db_session: AsyncSession,
) -> None:
    org_a = await _org(db_session, "alpha")
    org_b = await _org(db_session, "beta")
    first = await _work_item(db_session, org_a.id, "SAME-RECORD")
    second = await _work_item(db_session, org_b.id, "SAME-RECORD")

    assert first.id != second.id
    with pytest.raises(ConflictError):
        await _work_item(db_session, org_a.id, "SAME-RECORD")

    repo = WorkItemRepository(db_session)
    assert (
        await repo.get_by_source(
            organization_id=org_a.id, source="email", source_record_id="SAME-RECORD"
        )
        is not None
    )
    assert await repo.get(organization_id=org_b.id, entity_id=first.id) is None


async def test_cross_tenant_employee_reference_is_rejected(
    db_session: AsyncSession,
) -> None:
    org_a = await _org(db_session, "gamma")
    org_b = await _org(db_session, "delta")
    employee_b = await _employee(db_session, org_b.id)

    with pytest.raises(NotFoundError):
        await WorkItemService(db_session).create(
            organization_id=org_a.id,
            payload=WorkItemCreate(
                source="email",
                source_record_id="CROSS-1",
                title="Cross tenant",
                assigned_employee_id=employee_b.id,
            ),
        )


async def test_soft_delete_hides_records_without_erasing_history(
    db_session: AsyncSession,
) -> None:
    org = await _org(db_session, "epsilon")
    item = await _work_item(db_session, org.id, "SOFT-1")
    service = WorkItemService(db_session)

    await service.delete(organization_id=org.id, work_item_id=item.id)

    assert await service.repo.get(organization_id=org.id, entity_id=item.id) is None
    assert await service.list(organization_id=org.id) == []
    stored = (
        await db_session.execute(select(WorkItem).where(WorkItem.id == item.id))
    ).scalar_one()
    assert stored.deleted_at is not None


async def test_task_lifecycle_and_ai_execution_are_separate(
    db_session: AsyncSession,
) -> None:
    org = await _org(db_session, "zeta")
    user = await _user(db_session, org.id)
    employee = await _employee(db_session, org.id)
    item = await _work_item(db_session, org.id, "TASK-1")

    task_service = TaskService(db_session)
    task = await task_service.create(
        organization_id=org.id,
        payload=TaskCreate(
            title="Inspect pump",
            work_item_id=item.id,
            assigned_employee_id=employee.id,
            ai_required=True,
        ),
        created_by_user_id=user.id,
    )
    assert item.task_id == task.id
    assert item.status == WorkItemStatus.TRIAGED

    await task_service.transition(
        organization_id=org.id, task_id=task.id, status=TaskStatus.CLASSIFIED
    )
    await task_service.transition(
        organization_id=org.id, task_id=task.id, status=TaskStatus.ASSIGNED
    )

    execution_service = AIExecutionService(db_session)
    execution = await execution_service.start(
        organization_id=org.id,
        task_id=task.id,
        payload=AIExecutionCreate(provider="openai", model="gpt-test"),
    )
    assert execution.status == AIExecutionStatus.RUNNING
    assert (
        await task_service.get_or_404(organization_id=org.id, task_id=task.id)
    ).status == TaskStatus.AI_WORKING

    completed = await execution_service.complete(
        organization_id=org.id,
        execution_id=execution.id,
        payload=AIExecutionComplete(
            status=AIExecutionStatus.SUCCEEDED,
            output_summary="Replacement recommended",
            prompt_tokens=120,
            completion_tokens=40,
        ),
    )
    assert completed.status == AIExecutionStatus.SUCCEEDED
    assert completed.completed_at is not None
    assert (
        await task_service.get_or_404(organization_id=org.id, task_id=task.id)
    ).status == TaskStatus.AI_COMPLETED

    executions = await AIExecutionRepository(db_session).list_for_task(
        organization_id=org.id, task_id=task.id
    )
    assert [entry.id for entry in executions] == [execution.id]


async def test_invalid_task_transition_is_rejected(db_session: AsyncSession) -> None:
    org = await _org(db_session, "eta")
    user = await _user(db_session, org.id)
    task = await TaskService(db_session).create(
        organization_id=org.id,
        payload=TaskCreate(title="Unstarted"),
        created_by_user_id=user.id,
    )
    with pytest.raises(ConflictError):
        await TaskService(db_session).transition(
            organization_id=org.id, task_id=task.id, status=TaskStatus.COMPLETED
        )


async def test_approval_tracks_requester_decider_and_results(
    db_session: AsyncSession,
) -> None:
    org = await _org(db_session, "theta")
    requester = await _user(db_session, org.id, "requester@acme.test")
    approver = await _user(db_session, org.id, "approver@acme.test")
    task = await TaskService(db_session).create(
        organization_id=org.id,
        payload=TaskCreate(title="Send maintenance order"),
        created_by_user_id=requester.id,
    )
    task_service = TaskService(db_session)
    for status in (
        TaskStatus.CLASSIFIED,
        TaskStatus.ASSIGNED,
        TaskStatus.AI_WORKING,
        TaskStatus.AI_COMPLETED,
    ):
        await task_service.transition(
            organization_id=org.id, task_id=task.id, status=status
        )

    approvals = ApprovalService(db_session)
    approval = await approvals.create(
        organization_id=org.id,
        task_id=task.id,
        payload=ApprovalCreate(
            proposed_action="create_purchase_order",
            target_type="erp.purchase_order",
            target_id="PO-100",
            change_summary="Order one replacement bearing",
            payload={"sku": "BRG-42", "quantity": 1},
        ),
        requested_by_user_id=requester.id,
    )
    assert approval.status == ApprovalStatus.PENDING
    assert approval.requested_by_user_id == requester.id

    decided = await approvals.decide(
        organization_id=org.id,
        approval_id=approval.id,
        payload=ApprovalDecision(
            status=ApprovalStatus.APPROVED, decision_note="Budget approved"
        ),
        decided_by_user_id=approver.id,
    )
    assert decided.status == ApprovalStatus.APPROVED
    assert decided.decided_by_user_id == approver.id
    assert decided.decided_at is not None

    result = await approvals.record_result(
        organization_id=org.id,
        approval_id=approval.id,
        payload=ApprovalResult(
            execution_result={"erp_order_id": "PO-100", "status": "created"},
            verification_result={"verified": True, "source": "erp"},
        ),
    )
    assert result.executed_at is not None
    assert result.execution_result == {"erp_order_id": "PO-100", "status": "created"}
    assert result.verification_result == {"verified": True, "source": "erp"}
    assert await approvals.list(organization_id=org.id) == [result]


async def test_conversation_messages_are_ordered_and_tenant_scoped(
    db_session: AsyncSession,
) -> None:
    org_a = await _org(db_session, "iota")
    org_b = await _org(db_session, "kappa")
    user_a = await _user(db_session, org_a.id)
    service = ConversationService(db_session)
    conversation = await service.create(
        organization_id=org_a.id,
        payload=ConversationCreate(title="Pump triage"),
        created_by_user_id=user_a.id,
    )
    first = await service.add_message(
        organization_id=org_a.id,
        conversation_id=conversation.id,
        payload=MessageCreate(role="user", content="Vibration is high"),
        sender_user_id=user_a.id,
    )
    second = await service.add_message(
        organization_id=org_a.id,
        conversation_id=conversation.id,
        payload=MessageCreate(role="assistant", content="Inspect bearing"),
        sender_user_id=user_a.id,
    )
    assert (first.sequence, second.sequence) == (1, 2)
    assert [
        message.id
        for message in await service.list_messages(
            organization_id=org_a.id, conversation_id=conversation.id
        )
    ] == [first.id, second.id]

    with pytest.raises(NotFoundError):
        await service.get_or_404(
            organization_id=org_b.id, conversation_id=conversation.id
        )


async def test_industrial_telemetry_and_anomaly_flow(
    db_session: AsyncSession,
) -> None:
    org = await _org(db_session, "lambda")
    other_org = await _org(db_session, "mu")
    service = IndustrialService(db_session)

    line = await service.create_line(
        organization_id=org.id,
        payload=ProductionLineCreate(code="LINE-1", name="Assembly"),
    )
    machine = await service.create_machine(
        organization_id=org.id,
        payload=MachineCreate(
            code="M-1",
            name="Press",
            machine_type="hydraulic",
            production_line_id=line.id,
        ),
    )
    tag = await service.create_tag(
        organization_id=org.id,
        payload=IndustrialTagCreate(
            tag_key="press.vibration",
            name="Press vibration",
            data_type="numeric",
            machine_id=machine.id,
            production_line_id=line.id,
            unit="mm/s",
        ),
    )
    reading = await service.create_reading(
        organization_id=org.id,
        payload=SensorReadingCreate(
            tag_id=tag.id, value_float=7.4, recorded_at="2026-12-03T10:00:00Z"
        ),
    )
    assert reading.ingested_at is not None

    anomaly = await service.create_anomaly(
        organization_id=org.id,
        payload=AnomalyCreate(
            anomaly_type="vibration_threshold",
            severity=AnomalySeverity.HIGH,
            machine_id=machine.id,
            tag_id=tag.id,
            sensor_reading_id=reading.id,
            score=0.94,
        ),
    )
    recommendation = await service.create_recommendation(
        organization_id=org.id,
        payload=RecommendationCreate(
            title="Replace bearing",
            recommendation_type="maintenance",
            anomaly_id=anomaly.id,
            machine_id=machine.id,
            confidence=0.9,
        ),
    )
    assert recommendation.status == "proposed"
    assert (
        await service.list_readings(organization_id=org.id, tag_id=tag.id)
    )[0].id == reading.id

    with pytest.raises(NotFoundError):
        await service.create_reading(
            organization_id=other_org.id,
            payload=SensorReadingCreate(
                tag_id=tag.id,
                value_float=1.0,
                recorded_at="2026-12-03T10:00:00Z",
            ),
        )


async def test_source_event_ingestion_is_idempotent_and_creates_work_item(
    db_session: AsyncSession,
) -> None:
    org = await _org(db_session, "nu")
    service = IntegrationService(db_session)
    connector = await service.create_connector(
        organization_id=org.id,
        payload=ConnectorCreate(name="Email intake", connector_type=ConnectorType.EMAIL),
    )
    payload = SourceEventCreate(
        source="email",
        source_record_id="MSG-1",
        event_type="message.received",
        occurred_at="2026-12-03T09:00:00Z",
        connector_id=connector.id,
        payload={"subject": "Bearing noise"},
    )
    first = await service.ingest_event(organization_id=org.id, payload=payload)
    second = await service.ingest_event(organization_id=org.id, payload=payload)
    assert first.id == second.id

    work_item = await service.create_work_item_from_event(
        organization_id=org.id,
        event_id=first.id,
        payload=SourceEventWorkItemCreate(
            title="Bearing noise", category="maintenance"
        ),
    )
    assert work_item.source == "email"
    assert work_item.source_event_id == first.id
    assert work_item.source_record_id == "MSG-1"

    refreshed = await service.get_event(organization_id=org.id, event_id=first.id)
    assert refreshed.processed_at is not None


async def test_tenant_scoped_unique_constraints_allow_same_values_across_orgs(
    db_session: AsyncSession,
) -> None:
    org_a = await _org(db_session, "xi")
    org_b = await _org(db_session, "omicron")
    departments = DepartmentRepository(db_session)
    roles = RoleRepository(db_session)

    await departments.create(organization_id=org_a.id, name="Maintenance", code="MNT")
    await departments.create(organization_id=org_b.id, name="Maintenance", code="MNT")
    await roles.create(organization_id=org_a.id, name="Admin", slug="admin")
    await roles.create(organization_id=org_b.id, name="Admin", slug="admin")

    assert await departments.count(organization_id=org_a.id) == 1
    assert await departments.count(organization_id=org_b.id) == 1
    assert (
        await db_session.execute(select(func.count()).select_from(Role))
    ).scalar_one() == 2
