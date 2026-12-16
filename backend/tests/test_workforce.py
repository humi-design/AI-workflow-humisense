"""Layer 09 AI workforce integration tests."""

from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.auth import AuthSession
from app.models.email import EmailOutbox
from app.models.enums import MembershipStatus
from app.models.membership import OrganizationMembership
from app.models.work import Approval, Task
from app.repositories.base import utcnow
from app.repositories.identity import UserRoleRepository
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.user import UserRepository
from app.security import create_access_token, create_refresh_token, hash_token
from app.services.permissions import ensure_default_roles


async def _seed(db_session: AsyncSession, slug: str = "workforce-org"):
    org = await OrganizationRepository(db_session).create(name=slug, slug=slug)
    owner = await UserRepository(db_session).create(
        organization_id=org.id, email=f"owner@{slug}.test", hashed_password="hash"
    )
    reviewer = await UserRepository(db_session).create(
        organization_id=org.id, email=f"reviewer@{slug}.test", hashed_password="hash"
    )
    for user in (owner, reviewer):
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
    await db_session.commit()
    return org, owner, reviewer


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


def _install_defaults(client: TestClient, headers: dict[str, str]) -> list[dict]:
    response = client.post("/api/v1/workforce/agents/defaults", headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _agent_id(agents: list[dict], key: str) -> str:
    return next(agent["id"] for agent in agents if agent["key"] == key)


async def test_default_workforce_registry_and_tool_boundaries(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, _reviewer = await _seed(db_session, "workforce-registry")
    headers = await _headers(db_session, settings, owner.id, org.id)

    agents = _install_defaults(client, headers)
    assert len(agents) == 7
    assert {agent["agent_type"] for agent in agents} >= {
        "production",
        "industrial_investigation",
        "maintenance_support",
        "reporting",
        "email_communication",
        "data_analysis",
        "general_assistant",
    }
    overview = client.get("/api/v1/workforce/overview", headers=headers)
    assert overview.status_code == 200
    assert overview.json()["active_agents"] == 7

    tools = client.get("/api/v1/workforce/tools", headers=headers)
    assert tools.status_code == 200
    body = tools.json()
    assert "plc_write" in body["always_denied"]
    assert "shell" in body["always_denied"]
    assert any(tool["name"] == "read_task" for tool in body["tools"])
    assert any(
        tool["name"] == "send_external_communication" and tool["consequential"]
        for tool in body["tools"]
    )

    agent = next(item for item in agents if item["agent_type"] == "general_assistant")
    updated = client.patch(
        f"/api/v1/workforce/agents/{agent['id']}",
        headers=headers,
        json={"max_steps": 3},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["max_steps"] == 3
    assert updated.json()["execution_limits"]["max_steps"] == 3


async def test_agent_completes_a_multi_step_report_with_verification(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, _reviewer = await _seed(db_session, "workforce-report")
    headers = await _headers(db_session, settings, owner.id, org.id)
    agents = _install_defaults(client, headers)
    agent_id = _agent_id(agents, "general-work-assistant")

    response = client.post(
        "/api/v1/workforce/runs",
        headers=headers,
        json={
            "agent_id": agent_id,
            "input_text": "Prepare a production report for the plant.",
            "context": {},
            "idempotency_key": "report-run-1",
        },
    )
    assert response.status_code == 201, response.text
    run = response.json()
    assert run["status"] == "completed", run
    assert run["task_id"]
    assert run["result_json"]["summary"]
    assert run["verification_json"]["status"] == "verified"

    detail = client.get(f"/api/v1/workforce/runs/{run['id']}", headers=headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["steps"]
    assert all(step["verified"] for step in body["steps"] if step["kind"] == "tool")
    assert any(step["tool"] == "prepare_report" for step in body["steps"])
    assert body["audit_events"]

    duplicate = client.post(
        "/api/v1/workforce/runs",
        headers=headers,
        json={
            "agent_id": agent_id,
            "input_text": "Prepare a production report for the plant.",
            "idempotency_key": "report-run-1",
        },
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["id"] == run["id"]


async def test_agent_creates_a_verified_task_without_duplicating_it(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, _reviewer = await _seed(db_session, "workforce-task")
    headers = await _headers(db_session, settings, owner.id, org.id)
    agents = _install_defaults(client, headers)
    agent_id = _agent_id(agents, "general-work-assistant")

    response = client.post(
        "/api/v1/workforce/runs",
        headers=headers,
        json={
            "agent_id": agent_id,
            "input_text": "Create a task to inspect the conveyor belt within 2 days.",
            "context": {},
        },
    )
    assert response.status_code == 201, response.text
    run = response.json()
    assert run["status"] == "completed", run
    detail = client.get(f"/api/v1/workforce/runs/{run['id']}", headers=headers).json()
    create_step = next(step for step in detail["steps"] if step["tool"] == "create_task")
    assert create_step["verified"] is True
    created_task_id = create_step["output_json"]["task_id"]
    assert created_task_id

    await db_session.rollback()
    tasks = (
        (await db_session.execute(select(Task).where(Task.organization_id == org.id)))
        .scalars()
        .all()
    )
    assert len([task for task in tasks if task.id == created_task_id]) == 1
    assert any(
        task.title == "Create a task to inspect the conveyor belt within 2 days." for task in tasks
    )
    assert any(task.due_at is not None for task in tasks)


async def test_consequential_action_waits_for_approval_and_executes_exact_parameters(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, reviewer = await _seed(db_session, "workforce-approval")
    owner_headers = await _headers(db_session, settings, owner.id, org.id)
    reviewer_headers = await _headers(db_session, settings, reviewer.id, org.id)
    agents = _install_defaults(client, owner_headers)
    agent_id = _agent_id(agents, "email-communication-agent")

    response = client.post(
        "/api/v1/workforce/runs",
        headers=owner_headers,
        json={
            "agent_id": agent_id,
            "input_text": "Send an email to the customer about production status.",
            "context": {
                "recipient_email": "customer@example.com",
                "email_subject": "Production status",
                "email_body": "Line A is running normally.",
            },
            "idempotency_key": "approval-run-1",
        },
    )
    assert response.status_code == 201, response.text
    run = response.json()
    assert run["status"] == "awaiting_approval", run
    outbox = (await db_session.execute(select(EmailOutbox))).scalars().all()
    assert outbox == []
    await db_session.rollback()

    pending = client.get(
        "/api/v1/workforce/approvals", headers=owner_headers, params={"status": "pending"}
    )
    assert pending.status_code == 200
    approval = next(
        item for item in pending.json() if item["payload"]["workforce_run_id"] == run["id"]
    )
    original_hash = approval["parameters_hash"]
    edited_payload = dict(approval["payload"])
    edited_payload["arguments"] = {
        **edited_payload["arguments"],
        "subject": "Edited production status",
        "body": "The approved body is different.",
    }
    edited = client.post(
        f"/api/v1/workforce/approvals/{approval['id']}/edit",
        headers=reviewer_headers,
        json={"payload": edited_payload, "edit_note": "Clarify the subject."},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["version"] == 2
    assert edited.json()["parameters_hash"] != original_hash

    decision = client.post(
        f"/api/v1/workforce/approvals/{approval['id']}/decision",
        headers=reviewer_headers,
        json={"status": "approved", "decision_note": "Approved after edit."},
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["status"] == "approved"

    detail = client.get(f"/api/v1/workforce/runs/{run['id']}", headers=owner_headers)
    assert detail.status_code == 200
    assert detail.json()["status"] == "completed", detail.json()
    await db_session.rollback()
    executed = await db_session.get(Approval, approval["id"])
    assert executed is not None
    assert executed.executed_at is not None
    outbox = (await db_session.execute(select(EmailOutbox))).scalars().all()
    assert len(outbox) == 1
    assert outbox[0].subject == "Edited production status"
    assert outbox[0].status.value == "pending"


async def test_unauthorized_consequential_tool_is_denied_without_an_approval(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, _reviewer = await _seed(db_session, "workforce-denied")
    headers = await _headers(db_session, settings, owner.id, org.id)
    created = client.post(
        "/api/v1/workforce/agents",
        headers=headers,
        json={
            "key": "read-only-communicator",
            "name": "Read only communicator",
            "agent_type": "email_communication",
            "system_prompt": "You may not send external messages.",
            "allowed_tools": ["send_external_communication"],
            "permission_scope": ["work.read"],
        },
    )
    assert created.status_code == 201, created.text
    agent_id = created.json()["id"]

    forbidden_tool = client.post(
        "/api/v1/workforce/agents",
        headers=headers,
        json={
            "key": "plc-agent",
            "name": "PLC agent",
            "system_prompt": "Attempt a denied tool.",
            "allowed_tools": ["plc_write"],
        },
    )
    assert forbidden_tool.status_code == 400

    run = client.post(
        "/api/v1/workforce/runs",
        headers=headers,
        json={
            "agent_id": agent_id,
            "input_text": "Send an email to the customer about production status.",
            "context": {"recipient_email": "customer@example.com"},
        },
    )
    assert run.status_code == 201, run.text
    body = run.json()
    assert body["status"] == "failed", body
    assert body["escalation_task_id"]
    assert body["error_code"] == "tool_not_authorized"
    approvals = client.get(
        "/api/v1/workforce/approvals", headers=headers, params={"status": "pending"}
    ).json()
    assert approvals == []
    await db_session.rollback()
    outbox = (await db_session.execute(select(EmailOutbox))).scalars().all()
    assert outbox == []


async def test_expired_approval_closes_the_run_without_executing(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, _reviewer = await _seed(db_session, "workforce-expiry")
    headers = await _headers(db_session, settings, owner.id, org.id)
    agents = _install_defaults(client, headers)
    agent_id = _agent_id(agents, "email-communication-agent")
    run = client.post(
        "/api/v1/workforce/runs",
        headers=headers,
        json={
            "agent_id": agent_id,
            "input_text": "Send an email to the customer about production status.",
            "context": {
                "recipient_email": "customer@example.com",
                "email_subject": "Production status",
                "email_body": "Line A is running normally.",
            },
        },
    ).json()
    assert run["status"] == "awaiting_approval"
    await db_session.rollback()
    approval = (
        await db_session.execute(select(Approval).where(Approval.organization_id == org.id))
    ).scalar_one()
    approval.expires_at = utcnow() - timedelta(minutes=1)
    await db_session.commit()

    from app.services.work import ApprovalService

    expired = await ApprovalService(db_session).expire_due()
    assert expired == 1
    await db_session.commit()

    detail = client.get(f"/api/v1/workforce/runs/{run['id']}", headers=headers)
    assert detail.json()["status"] == "failed"
    assert detail.json()["error_code"] == "approval_expired"
    await db_session.rollback()
    outbox = (await db_session.execute(select(EmailOutbox))).scalars().all()
    assert outbox == []
    task = await db_session.get(Task, run["task_id"])
    assert task is not None
    assert task.status.value == "cancelled"


async def test_rejected_consequential_action_does_not_execute(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, reviewer = await _seed(db_session, "workforce-reject")
    owner_headers = await _headers(db_session, settings, owner.id, org.id)
    reviewer_headers = await _headers(db_session, settings, reviewer.id, org.id)
    agents = _install_defaults(client, owner_headers)
    agent_id = _agent_id(agents, "email-communication-agent")

    run = client.post(
        "/api/v1/workforce/runs",
        headers=owner_headers,
        json={
            "agent_id": agent_id,
            "input_text": "Send an email to the customer about production status.",
            "context": {
                "recipient_email": "customer@example.com",
                "email_subject": "Production status",
                "email_body": "Line A is running normally.",
            },
            "idempotency_key": "reject-run-1",
        },
    ).json()
    approval = next(
        item
        for item in client.get(
            "/api/v1/workforce/approvals",
            headers=owner_headers,
            params={"status": "pending"},
        ).json()
        if item["payload"]["workforce_run_id"] == run["id"]
    )
    decision = client.post(
        f"/api/v1/workforce/approvals/{approval['id']}/decision",
        headers=reviewer_headers,
        json={"status": "rejected", "decision_note": "Do not contact the customer."},
    )
    assert decision.status_code == 200, decision.text
    detail = client.get(f"/api/v1/workforce/runs/{run['id']}", headers=owner_headers)
    assert detail.json()["status"] == "rejected"
    outbox = (await db_session.execute(select(EmailOutbox))).scalars().all()
    assert outbox == []
