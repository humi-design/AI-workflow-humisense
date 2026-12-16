"""Layer 10 AI Companion integration tests."""

from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.auth import AuthSession
from app.models.collaboration import Conversation, Document, KnowledgeRecord
from app.models.enums import (
    DocumentStatus,
    KnowledgeStatus,
    MachineStatus,
    MembershipStatus,
    ProductionLineStatus,
    TaskStatus,
    WorkItemPriority,
    WorkItemStatus,
)
from app.models.industrial import Machine, ProductionLine
from app.models.membership import OrganizationMembership
from app.models.people import Employee
from app.models.work import Approval, Task, WorkItem
from app.repositories.base import utcnow
from app.repositories.identity import (
    PermissionRepository,
    RoleRepository,
    UserRoleRepository,
)
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.user import UserRepository
from app.security import create_access_token, create_refresh_token, hash_token
from app.services.permissions import COPILOT_READ, COPILOT_USE, ensure_default_roles
from app.services.retention import RetentionService


async def _seed(db_session: AsyncSession, slug: str = "companion-org"):
    org = await OrganizationRepository(db_session).create(name=slug, slug=slug)
    owner = await UserRepository(db_session).create(
        organization_id=org.id, email=f"owner@{slug}.test", hashed_password="hash"
    )
    reviewer = await UserRepository(db_session).create(
        organization_id=org.id, email=f"reviewer@{slug}.test", hashed_password="hash"
    )
    limited = await UserRepository(db_session).create(
        organization_id=org.id, email=f"limited@{slug}.test", hashed_password="hash"
    )
    for user in (owner, reviewer, limited):
        await MembershipRepository(db_session).add(
            OrganizationMembership(
                organization_id=org.id, user_id=user.id, status=MembershipStatus.ACTIVE
            )
        )
    roles = await ensure_default_roles(db_session, organization_id=org.id)
    for user in (owner, reviewer):
        await UserRoleRepository(db_session).assign(
            organization_id=org.id, user_id=user.id, role_id=roles["owner"].id
        )
    companion_role = await RoleRepository(db_session).create(
        organization_id=org.id,
        name="Companion only",
        slug="companion-only",
        description="Can use the companion but cannot read work records.",
    )
    permissions = PermissionRepository(db_session)
    for code in (COPILOT_READ, COPILOT_USE):
        permission = await permissions.get_by_code(code)
        assert permission is not None
        await RoleRepository(db_session).add_permission(
            role_id=companion_role.id, permission_id=permission.id
        )
    await UserRoleRepository(db_session).assign(
        organization_id=org.id, user_id=limited.id, role_id=companion_role.id
    )
    employee = Employee(
        organization_id=org.id,
        user_id=owner.id,
        employee_number="EMP-001",
        first_name="Ada",
        last_name="Operator",
        email=owner.email,
        job_title="Shift supervisor",
    )
    db_session.add(employee)
    await db_session.commit()
    return org, owner, reviewer, limited, employee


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


async def _seed_work_context(
    db_session: AsyncSession, org_id: str, owner_id: str, employee_id: str
) -> tuple[Task, WorkItem, Approval, KnowledgeRecord, Document, Machine]:
    task = Task(
        organization_id=org_id,
        created_by_user_id=owner_id,
        assigned_employee_id=employee_id,
        title="Inspect pump vibration",
        description="Review the high vibration alarm on pump P-101.",
        status=TaskStatus.ASSIGNED,
        priority=WorkItemPriority.HIGH,
        category="maintenance",
        requires_approval=False,
        ai_required=False,
    )
    db_session.add(task)
    await db_session.flush()
    work_item = WorkItem(
        organization_id=org_id,
        created_by_user_id=owner_id,
        assigned_employee_id=employee_id,
        source="test",
        source_record_id=f"companion-work-item-{uuid.uuid4()}",
        title="Pump P-101 vibration alarm",
        description="Operator reported unusual vibration on pump P-101.",
        status=WorkItemStatus.NEW,
        priority=WorkItemPriority.HIGH,
        task_id=task.id,
    )
    db_session.add(work_item)
    approval = Approval(
        organization_id=org_id,
        task_id=task.id,
        requested_by_user_id=owner_id,
        proposed_action="inspect_pump",
        target_type="machine",
        target_id="machine-p101",
        change_summary="Inspect pump before restart.",
        payload={"machine": "P-101"},
        version=1,
        evidence_json=[],
    )
    db_session.add(approval)
    knowledge = KnowledgeRecord(
        organization_id=org_id,
        work_item_id=work_item.id,
        title="Pump vibration procedure",
        content="Inspect the pump coupling and bearing when vibration exceeds the alarm limit.",
        summary="Pump vibration inspection procedure.",
        knowledge_type="procedure",
        source="test",
        source_record_id=f"companion-knowledge-{uuid.uuid4()}",
        tags=["pump", "vibration"],
        version=1,
        status=KnowledgeStatus.ACTIVE,
    )
    db_session.add(knowledge)
    document = Document(
        organization_id=org_id,
        work_item_id=work_item.id,
        title="Pump maintenance manual",
        document_type="manual",
        source="test",
        source_record_id=f"companion-document-{uuid.uuid4()}",
        mime_type="text/plain",
        status=DocumentStatus.AVAILABLE,
        metadata_json={
            "extracted_text": (
                "Pump P-101 maintenance: inspect coupling alignment and bearing temperature."
            )
        },
    )
    db_session.add(document)
    line = ProductionLine(
        organization_id=org_id,
        code=f"LINE-{uuid.uuid4().hex[:6]}",
        name="Line 1",
        status=ProductionLineStatus.ACTIVE,
    )
    db_session.add(line)
    await db_session.flush()
    machine = Machine(
        organization_id=org_id,
        production_line_id=line.id,
        code=f"P-{uuid.uuid4().hex[:6]}",
        name="Feed pump",
        machine_type="centrifugal pump",
        status=MachineStatus.RUNNING,
    )
    db_session.add(machine)
    await db_session.commit()
    return task, work_item, approval, knowledge, document, machine


def _create_conversation(client: TestClient, headers: dict[str, str], **payload) -> dict:
    response = client.post("/api/v1/companion/conversations", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _send(
    client: TestClient,
    headers: dict[str, str],
    conversation_id: str,
    content: str,
    **payload,
) -> dict:
    response = client.post(
        f"/api/v1/companion/conversations/{conversation_id}/messages",
        headers=headers,
        json={"content": content, **payload},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_companion_conversation_persistence_search_and_deletion(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, _reviewer, _limited, employee = await _seed(db_session, "companion-persist")
    headers = await _headers(db_session, settings, owner.id, org.id)
    await _seed_work_context(db_session, org.id, owner.id, employee.id)
    conversation = _create_conversation(client, headers, title="Shift handover")
    detail = _send(
        client,
        headers,
        conversation["id"],
        "Summarize the open pump vibration work.",
    )
    assert len(detail["messages"]) == 2
    assert detail["messages"][0]["role"] == "user"
    assert detail["messages"][1]["role"] == "assistant"
    assert detail["conversation"]["title"] == "Shift handover"
    assert detail["conversation"]["retention_days"] == settings.companion_retention_days
    assert detail["messages"][1]["citations"]

    listed = client.get(
        "/api/v1/companion/conversations", headers=headers, params={"query": "vibration"}
    )
    assert listed.status_code == 200, listed.text
    assert [row["id"] for row in listed.json()] == [conversation["id"]]

    renamed = client.patch(
        f"/api/v1/companion/conversations/{conversation['id']}",
        headers=headers,
        json={"title": "Pump handover"},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["title"] == "Pump handover"

    deleted = client.delete(
        f"/api/v1/companion/conversations/{conversation['id']}", headers=headers
    )
    assert deleted.status_code == 204, deleted.text
    missing = client.get(f"/api/v1/companion/conversations/{conversation['id']}", headers=headers)
    assert missing.status_code == 404


async def test_companion_context_citations_and_explicit_references(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, _reviewer, _limited, employee = await _seed(db_session, "companion-context")
    headers = await _headers(db_session, settings, owner.id, org.id)
    task, work_item, _approval, knowledge, document, machine = await _seed_work_context(
        db_session, org.id, owner.id, employee.id
    )
    conversation = _create_conversation(
        client,
        headers,
        context_refs=[
            {"type": "work_item", "id": work_item.id, "label": "Pump alarm"},
            {"type": "machine", "id": machine.id, "label": "P-101"},
        ],
    )
    detail = _send(
        client,
        headers,
        conversation["id"],
        "What does the pump vibration procedure say?",
    )
    source_types = {item["source_type"] for item in detail["citations"]}
    source_ids = {item["source_id"] for item in detail["citations"]}
    assert {"work_item", "task", "knowledge", "document", "asset"} <= source_types
    assert work_item.id in source_ids
    assert task.id in source_ids
    assert knowledge.id in source_ids
    assert document.id in source_ids
    assert machine.id in source_ids
    assert any(section["name"] == "reference:work_item" for section in detail["context_sections"])
    assert any(section["name"] == "reference:machine" for section in detail["context_sections"])
    assert detail["messages"][1]["used_llm"] is False
    assert "[C" in detail["messages"][1]["content"]


async def test_companion_enforces_permissions_and_tenant_boundaries(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, _reviewer, limited, employee = await _seed(db_session, "companion-perms")
    owner_headers = await _headers(db_session, settings, owner.id, org.id)
    limited_headers = await _headers(db_session, settings, limited.id, org.id)
    _task, work_item, _approval, _knowledge, _document, _machine = await _seed_work_context(
        db_session, org.id, owner.id, employee.id
    )

    limited_conversation = _create_conversation(client, limited_headers)
    denied = client.post(
        f"/api/v1/companion/conversations/{limited_conversation['id']}/messages",
        headers=limited_headers,
        json={
            "content": "Read this work item.",
            "context_refs": [{"type": "work_item", "id": work_item.id}],
        },
    )
    assert denied.status_code == 403, denied.text

    general = _send(client, limited_headers, limited_conversation["id"], "Explain a KPI.")
    assert general["messages"][1]["citations"] == []
    assert any(
        section["name"] == "work" and section["status"] == "unavailable"
        for section in general["context_sections"]
    )

    other_org, other_owner, _other_reviewer, _other_limited, other_employee = await _seed(
        db_session, "companion-other"
    )
    other_headers = await _headers(db_session, settings, other_owner.id, other_org.id)
    other_conversation = _create_conversation(client, other_headers)
    cross_tenant = client.get(
        f"/api/v1/companion/conversations/{other_conversation['id']}", headers=owner_headers
    )
    assert cross_tenant.status_code == 404

    owner_conversation = _create_conversation(client, owner_headers)
    generic_list = client.get("/api/v1/conversations", headers=owner_headers)
    assert generic_list.status_code == 200, generic_list.text
    assert owner_conversation["id"] not in {row["id"] for row in generic_list.json()}
    generic_detail = client.get(
        f"/api/v1/conversations/{owner_conversation['id']}", headers=owner_headers
    )
    assert generic_detail.status_code == 404, generic_detail.text
    generic_message = client.post(
        f"/api/v1/conversations/{owner_conversation['id']}/messages",
        headers=owner_headers,
        json={"role": "user", "content": "Bypass the companion service."},
    )
    assert generic_message.status_code == 404, generic_message.text
    generic_create = client.post(
        "/api/v1/conversations",
        headers=owner_headers,
        json={"title": "Bypass", "metadata_json": {"surface": "companion"}},
    )
    assert generic_create.status_code == 400, generic_create.text

    _other_task, other_work_item, _a, _k, _d, _m = await _seed_work_context(
        db_session, other_org.id, other_owner.id, other_employee.id
    )
    foreign = client.post(
        f"/api/v1/companion/conversations/{owner_conversation['id']}/messages",
        headers=owner_headers,
        json={
            "content": "Read another tenant's work item.",
            "context_refs": [{"type": "work_item", "id": other_work_item.id}],
        },
    )
    assert foreign.status_code == 404, foreign.text


async def test_companion_handoff_to_task_report_investigation_approval_and_workforce(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, reviewer, _limited, employee = await _seed(db_session, "companion-handoff")
    headers = await _headers(db_session, settings, owner.id, org.id)
    reviewer_headers = await _headers(db_session, settings, reviewer.id, org.id)
    _task, work_item, _approval, _knowledge, _document, _machine = await _seed_work_context(
        db_session, org.id, owner.id, employee.id
    )
    conversation = _create_conversation(
        client,
        headers,
        context_refs=[{"type": "work_item", "id": work_item.id}],
    )
    _send(client, headers, conversation["id"], "Prepare the pump follow-up.")

    task_handoff = client.post(
        f"/api/v1/companion/conversations/{conversation['id']}/handoff",
        headers=headers,
        json={"type": "task", "title": "Follow up on pump", "instructions": "Check bearing."},
    )
    assert task_handoff.status_code == 201, task_handoff.text
    task_id = task_handoff.json()["task_id"]
    task = client.get(f"/api/v1/tasks/{task_id}", headers=headers)
    assert task.status_code == 200
    assert "Check bearing." in task.json()["description"]

    report = client.post(
        f"/api/v1/companion/conversations/{conversation['id']}/handoff",
        headers=headers,
        json={"type": "report", "title": "Pump report"},
    )
    assert report.status_code == 201, report.text
    assert report.json()["task_id"]

    investigation = client.post(
        f"/api/v1/companion/conversations/{conversation['id']}/handoff",
        headers=headers,
        json={"type": "investigation", "instructions": "Why did pump vibration rise?"},
    )
    assert investigation.status_code == 201, investigation.text
    assert investigation.json()["investigation_id"]

    approval = client.post(
        f"/api/v1/companion/conversations/{conversation['id']}/handoff",
        headers=headers,
        json={
            "type": "approval",
            "title": "Approve pump restart",
            "instructions": "Restart P-101.",
        },
    )
    assert approval.status_code == 201, approval.text
    approval_id = approval.json()["approval_id"]
    assert approval.json()["requires_approval"] is True
    self_decision = client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        headers=headers,
        json={"status": "approved"},
    )
    assert self_decision.status_code == 403, self_decision.text
    decided = client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        headers=reviewer_headers,
        json={"status": "approved"},
    )
    assert decided.status_code == 200, decided.text

    workforce = client.post(
        f"/api/v1/companion/conversations/{conversation['id']}/handoff",
        headers=headers,
        json={"type": "workforce", "instructions": "Summarize open work for the shift."},
    )
    assert workforce.status_code == 201, workforce.text
    assert workforce.json()["run_id"]

    detail = client.get(f"/api/v1/companion/conversations/{conversation['id']}", headers=headers)
    assert detail.status_code == 200
    handoffs = [
        message["metadata_json"]["handoff"]
        for message in detail.json()["messages"]
        if "handoff" in message["metadata_json"]
    ]
    assert {item["type"] for item in handoffs} >= {
        "task",
        "report",
        "investigation",
        "approval",
        "workforce",
    }


async def test_companion_retention_purges_expired_conversations(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, _reviewer, _limited, _employee = await _seed(db_session, "companion-retention")
    headers = await _headers(db_session, settings, owner.id, org.id)
    conversation = _create_conversation(client, headers, title="Expired chat")
    service = RetentionService(db_session, settings=settings)
    await service.upsert_policy(
        organization_id=org.id,
        data_class="companion_conversations",
        retention_days=1,
    )
    record = (
        await db_session.execute(select(Conversation).where(Conversation.id == conversation["id"]))
    ).scalar_one()
    record.updated_at = utcnow() - timedelta(days=2)
    await db_session.commit()
    run = await service.execute(
        organization_id=org.id, data_class="companion_conversations", dry_run=False
    )
    assert run.status == "succeeded"
    assert run.deleted_count == 1
    remaining = (
        await db_session.execute(select(Conversation).where(Conversation.id == conversation["id"]))
    ).scalar_one_or_none()
    assert remaining is None


def test_companion_citation_filtering_rejects_invented_sources(settings: Settings) -> None:
    from types import SimpleNamespace

    from app.companion.contracts import ContextItem
    from app.companion.service import CompanionService

    service = CompanionService(None, settings)  # type: ignore[arg-type]
    assembly = SimpleNamespace(
        items=[ContextItem("C1", "task", "task-1", "Inspect pump", "Inspect the bearing.")]
    )
    filtered = service._sanitize_citations("Check [C1] and [C99].", assembly)
    assert "[C1]" in filtered
    assert "[unverified source]" in filtered
    assert "[C99]" not in filtered

    no_source = service._sanitize_citations("Inspect [C2].", assembly)
    assert "[C2]" not in no_source
    assert "[unverified source]" in no_source

    appended = service._sanitize_citations("Inspect the bearing.", assembly)
    assert "Sources: [C1] Inspect pump" in appended
