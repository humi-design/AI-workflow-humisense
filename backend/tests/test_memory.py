"""Layer 12 organizational memory tests against real MySQL."""

from __future__ import annotations

import io
import uuid
import zipfile

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.companion.context import CompanionContextAssembler
from app.copilot.evidence import EvidenceRetriever
from app.copilot.intent import IntentEngine
from app.core.config import Settings
from app.models.enums import MembershipStatus
from app.models.membership import OrganizationMembership
from app.repositories.identity import UserRoleRepository
from app.repositories.people import DepartmentRepository, EmployeeRepository
from app.repositories.user import UserRepository
from app.services.permissions import (
    COPILOT_READ,
    INDUSTRIAL_READ,
    MEMORY_READ,
    WORK_READ,
)
from app.workforce.tools import ToolExecutor
from tests.test_api_work import _headers, _seed


async def _user(
    db_session: AsyncSession,
    settings: Settings,
    *,
    org_id: str,
    role: str,
    label: str,
    department_id: str | None = None,
):
    user = await UserRepository(db_session).create(
        organization_id=org_id,
        email=f"{label}-{uuid.uuid4().hex[:8]}@memory.test",
        hashed_password="hash",
    )
    from app.repositories.membership import MembershipRepository

    await MembershipRepository(db_session).add(
        OrganizationMembership(
            organization_id=org_id, user_id=user.id, status=MembershipStatus.ACTIVE
        )
    )
    from app.services.permissions import ensure_default_roles

    roles = await ensure_default_roles(db_session, organization_id=org_id)
    await UserRoleRepository(db_session).assign(
        organization_id=org_id, user_id=user.id, role_id=roles[role].id
    )
    if department_id:
        await EmployeeRepository(db_session).create(
            organization_id=org_id,
            user_id=user.id,
            department_id=department_id,
            employee_number=f"E-{uuid.uuid4().hex[:6]}",
            first_name=label,
            last_name="Tester",
            email=user.email,
        )
    await db_session.commit()
    return user, await _headers(db_session, settings, user.id, org_id)


def _record_payload(**overrides):
    payload = {
        "memory_type": "machine_history",
        "title": "Bearing replacement on press 7",
        "content": (
            "The bearing on press 7 was replaced after a rising vibration trend. "
            "The root cause was inadequate lubrication over two shifts."
        ),
        "summary": "Bearing replacement and lubrication root cause.",
        "source": "manual",
        "access_scope": "organization",
        "tags": ["bearing", "vibration", "maintenance"],
    }
    payload.update(overrides)
    return payload


async def test_memory_create_search_feedback_versions_and_delete(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, _ = await _seed(db_session, "memory-core")
    headers = await _headers(db_session, settings, user.id, org.id)

    created = client.post("/api/v1/memory/records", headers=headers, json=_record_payload())
    assert created.status_code == 201, created.text
    body = created.json()
    record = body["record"]
    assert body["duplicate"] is False
    assert body["chunks"] >= 1
    assert body["embedding_model"].startswith("local-hash-v1")
    assert record["verification_status"] == "unverified"

    searched = client.get("/api/v1/memory/search?q=bearing&mode=hybrid", headers=headers)
    assert searched.status_code == 200, searched.text
    assert searched.json()["total"] >= 1
    assert searched.json()["results"][0]["citation"].startswith("memory:")

    detail = client.get(f"/api/v1/memory/records/{record['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["chunk_count"] >= 1
    assert detail.json()["versions"][0]["version"] == 1

    listed = client.get("/api/v1/memory/records", headers=headers)
    assert listed.status_code == 200
    assert any(item["id"] == record["id"] for item in listed.json())
    stats = client.get("/api/v1/memory/stats", headers=headers)
    assert stats.status_code == 200
    assert stats.json()["total"] >= 1
    assert stats.json()["unverified"] >= 1

    confirmed = client.post(
        f"/api/v1/memory/records/{record['id']}/feedback",
        headers=headers,
        json={"feedback_type": "confirm", "note": "Verified with the maintenance log."},
    )
    assert confirmed.status_code == 201, confirmed.text
    assert confirmed.json()["status"] == "applied"

    corrected = client.post(
        f"/api/v1/memory/records/{record['id']}/feedback",
        headers=headers,
        json={
            "feedback_type": "correct",
            "corrected_title": "Bearing replacement on press 7",
            "corrected_content": (
                "The bearing was replaced and the lubrication interval was corrected."
            ),
            "note": "Updated after the maintenance review.",
        },
    )
    assert corrected.status_code == 201, corrected.text
    detail = client.get(f"/api/v1/memory/records/{record['id']}", headers=headers)
    assert detail.json()["version"] == 2
    assert "lubrication interval" in detail.json()["content"]
    assert detail.json()["verification_status"] == "verified"
    assert len(detail.json()["versions"]) == 2
    assert len(detail.json()["feedback"]) == 2
    assert len(detail.json()["learning_events"]) == 1

    outdated = client.post(
        f"/api/v1/memory/records/{record['id']}/feedback",
        headers=headers,
        json={"feedback_type": "outdated", "note": "The lubrication procedure changed."},
    )
    assert outdated.status_code == 201
    assert (
        client.get(f"/api/v1/memory/records/{record['id']}", headers=headers).json()[
            "verification_status"
        ]
        == "outdated"
    )

    deleted = client.delete(f"/api/v1/memory/records/{record['id']}", headers=headers)
    assert deleted.status_code == 204, deleted.text
    assert client.get(f"/api/v1/memory/records/{record['id']}", headers=headers).status_code == 404
    assert client.get("/api/v1/memory/search?q=bearing", headers=headers).json()["total"] == 0


async def test_memory_duplicate_detection_and_learning(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, _ = await _seed(db_session, "memory-duplicate")
    headers = await _headers(db_session, settings, user.id, org.id)
    first = client.post("/api/v1/memory/records", headers=headers, json=_record_payload())
    assert first.status_code == 201
    second = client.post(
        "/api/v1/memory/records",
        headers=headers,
        json=_record_payload(title="Same content, another title"),
    )
    assert second.status_code == 201
    assert second.json()["duplicate"] is True
    assert second.json()["record"]["id"] == first.json()["record"]["id"]

    event = client.post(
        "/api/v1/memory/learning/events",
        headers=headers,
        json={
            "event_type": "recommendation_outcome",
            "outcome": "accepted",
            "memory_record_id": first.json()["record"]["id"],
            "details_json": {"accepted_by": "maintenance"},
        },
    )
    assert event.status_code == 201, event.text
    assert event.json()["outcome"] == "accepted"
    listed = client.get("/api/v1/memory/learning/events", headers=headers)
    assert listed.status_code == 200
    assert any(item["id"] == event.json()["id"] for item in listed.json())


async def test_memory_permission_scopes_and_tenant_isolation(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, owner, _, _ = await _seed(db_session, "memory-scope")
    owner_headers = await _headers(db_session, settings, owner.id, org.id)
    department = await DepartmentRepository(db_session).create(
        organization_id=org.id, name="Maintenance", code="MAINT"
    )
    member, member_headers = await _user(
        db_session,
        settings,
        org_id=org.id,
        role="member",
        label="member",
        department_id=department.id,
    )
    outsider, outsider_headers = await _user(
        db_session, settings, org_id=org.id, role="member", label="outsider"
    )
    other_org, other_user, _, _ = await _seed(db_session, "memory-scope-other")
    other_org_headers = await _headers(db_session, settings, other_user.id, other_org.id)

    private = client.post(
        "/api/v1/memory/records",
        headers=owner_headers,
        json=_record_payload(
            title="Private owner note",
            content="Private owner note about press 7.",
            access_scope="private",
        ),
    )
    assert private.status_code == 201, private.text
    private_id = private.json()["record"]["id"]
    assert (
        client.get(f"/api/v1/memory/records/{private_id}", headers=member_headers).status_code
        == 404
    )

    department_record = client.post(
        "/api/v1/memory/records",
        headers=owner_headers,
        json=_record_payload(
            title="Maintenance department procedure",
            content="Maintenance department procedure for bearing lubrication.",
            access_scope="department",
            department_id=department.id,
        ),
    )
    assert department_record.status_code == 201, department_record.text
    department_id = department_record.json()["record"]["id"]
    assert (
        client.get(f"/api/v1/memory/records/{department_id}", headers=member_headers).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/memory/records/{department_id}", headers=outsider_headers).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/memory/records/{private_id}", headers=other_org_headers).status_code
        == 404
    )
    assert (
        client.get("/api/v1/memory/search?q=lubrication", headers=other_org_headers).json()["total"]
        == 0
    )
    assert member.id != outsider.id


async def test_memory_document_upload_text_and_excel(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, _ = await _seed(db_session, "memory-docs")
    headers = await _headers(db_session, settings, user.id, org.id)

    text_upload = client.post(
        "/api/v1/memory/ingest/upload",
        headers=headers,
        data={
            "memory_type": "operational_procedure",
            "tags": "pump,maintenance",
            "title": "Pump maintenance note",
        },
        files={
            "file": (
                "pump.txt",
                b"Pump maintenance requires weekly vibration checks.",
                "text/plain",
            )
        },
    )
    assert text_upload.status_code == 201, text_upload.text
    assert text_upload.json()["record"]["document_id"]
    assert text_upload.json()["chunks"] >= 1

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            (
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Line 1</t></is></c>'
                '<c r="B1" t="inlineStr"><is><t>'
                "Bearing vibration exceeded the alarm limit"
                "</t></is></c>"
                "</row></sheetData></worksheet>"
            ),
        )
    xlsx_upload = client.post(
        "/api/v1/memory/ingest/upload",
        headers=headers,
        data={"memory_type": "production_history", "title": "Shift report spreadsheet"},
        files={
            "file": (
                "shift.xlsx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert xlsx_upload.status_code == 201, xlsx_upload.text
    assert "Bearing vibration" in xlsx_upload.json()["record"]["content"]


async def test_memory_integrates_copilot_companion_and_workforce(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, _ = await _seed(db_session, "memory-integration")
    headers = await _headers(db_session, settings, user.id, org.id)
    created = client.post("/api/v1/memory/records", headers=headers, json=_record_payload())
    assert created.status_code == 201, created.text
    memory_id = created.json()["record"]["id"]

    intent = await IntentEngine(db_session, settings).interpret(
        organization_id=org.id,
        question="Why did press 7 have a bearing vibration problem?",
    )
    permissions = {INDUSTRIAL_READ, MEMORY_READ, WORK_READ, COPILOT_READ}
    retriever = EvidenceRetriever(
        db_session, settings, principal_permissions=tuple(permissions), user_id=user.id
    )
    bundles = await retriever.retrieve(organization_id=org.id, intent=intent, sources=["memory"])
    assert bundles[0].status == "ok"
    assert any(item.source_id == memory_id for item in bundles[0].items)

    assembly = await CompanionContextAssembler(db_session, settings).assemble(
        organization_id=org.id,
        user_id=user.id,
        question="What do we know about bearing vibration?",
        permissions=permissions,
    )
    assert any(section.name == "organizational_memory" for section in assembly.sections)
    assert any(item.source_type == "memory" for item in assembly.items)

    executor = ToolExecutor(
        db_session,
        settings=settings,
        organization_id=org.id,
        user_id=user.id,
        permissions={MEMORY_READ, WORK_READ},
        agent=object(),  # type: ignore[arg-type]
        run=object(),  # type: ignore[arg-type]
    )
    outcome = await executor._tool_search_knowledge({"query": "bearing vibration"})
    assert outcome.output["organizational_memory"]
    assert any(item["type"] == "memory" for item in outcome.evidence)
