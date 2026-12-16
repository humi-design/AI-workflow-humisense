"""Milestone 05F: comments, approval expiry, documents, audit export, REST and demo."""

from __future__ import annotations

import asyncio
import json
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import create_app
from app.connectors.base import build_context
from app.connectors.bootstrap import build_connector_registry
from app.connectors.rest_connector import validate_outbound_url
from app.core.config import Settings
from app.core.errors import BadRequestError
from app.demo import DEMO_PASSWORD, seed_demo
from app.models.enums import ApprovalStatus
from app.models.work import Approval
from app.repositories.base import utcnow
from tests.conftest import build_settings
from tests.test_api_work import _headers, _seed


def _client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings), raise_server_exceptions=False)


async def test_task_comments_and_approval_expiry(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, employee = await _seed(db_session, "05f-work")
    headers = await _headers(db_session, settings, user.id, org.id)

    created = client.post(
        "/api/v1/tasks",
        headers=headers,
        json={
            "title": "Investigate drift",
            "assigned_employee_id": employee.id,
            "requires_approval": True,
        },
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]

    comment = client.post(
        f"/api/v1/tasks/{task_id}/comments",
        headers=headers,
        json={"body": "Please attach the last 30 readings."},
    )
    assert comment.status_code == 201, comment.text
    assert comment.json()["body"].startswith("Please attach")
    listed = client.get(f"/api/v1/tasks/{task_id}/comments", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    approval = Approval(
        organization_id=org.id,
        task_id=task_id,
        requested_by_user_id=user.id,
        proposed_action="pause_line",
        target_type="production_line",
        change_summary="Test expiry",
        payload={},
        status=ApprovalStatus.PENDING,
        expires_at=utcnow() - timedelta(minutes=1),
    )
    db_session.add(approval)
    await db_session.commit()

    from app.services.work import ApprovalService

    expired = await ApprovalService(db_session).expire_due()
    await db_session.commit()
    assert expired == 1
    refreshed = await db_session.get(Approval, approval.id)
    assert refreshed is not None
    assert refreshed.status == ApprovalStatus.EXPIRED
    assert refreshed.decided_at is not None


async def test_audit_export_has_manifest(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org, user, _, _ = await _seed(db_session, "05f-audit")
    headers = await _headers(db_session, settings, user.id, org.id)
    client.post(
        "/api/v1/work-items",
        headers=headers,
        json={"source": "email", "source_record_id": "AUD-1", "title": "Audit me"},
    )

    exported = client.get("/api/v1/audit-events/export?format=json", headers=headers)
    assert exported.status_code == 200, exported.text
    body = exported.json()
    assert body["event_count"] == len(body["events"])
    assert len(body["hash_chain_sha256"]) == 64
    assert exported.headers["x-audit-manifest-sha256"] == body["hash_chain_sha256"]

    as_csv = client.get("/api/v1/audit-events/export?format=csv", headers=headers)
    assert as_csv.status_code == 200
    assert "action" in as_csv.text
    assert "text/csv" in as_csv.headers["content-type"]


async def test_document_lifecycle(settings: Settings, db_session: AsyncSession, tmp_path) -> None:
    org, user, _, _ = await _seed(db_session, "05f-doc")
    scoped = build_settings(document_storage_path=str(tmp_path))
    headers = await _headers(db_session, scoped, user.id, org.id)
    with _client(scoped) as client:
        uploaded = client.post(
            "/api/v1/documents/upload",
            headers=headers,
            files={"file": ("note.txt", b"calibration note", "text/plain")},
            data={"title": "Calibration note", "document_type": "procedure"},
        )
        assert uploaded.status_code == 201, uploaded.text
        document = uploaded.json()
        assert document["size_bytes"] == len(b"calibration note")
        assert document["metadata_json"]["version"] == 1

        listed = client.get("/api/v1/documents", headers=headers)
        assert listed.status_code == 200
        assert listed.json()[0]["id"] == document["id"]

        downloaded = client.get(f"/api/v1/documents/{document['id']}/download", headers=headers)
        assert downloaded.status_code == 200, downloaded.text
        assert downloaded.content == b"calibration note"
        audit = client.get(
            "/api/v1/audit-events?action=document.downloaded", headers=headers
        )
        assert audit.status_code == 200, audit.text
        assert len(audit.json()) == 1

        version = client.post(
            f"/api/v1/documents/{document['id']}/versions",
            headers=headers,
            files={"file": ("note-v2.txt", b"second version", "text/plain")},
        )
        assert version.status_code == 201, version.text
        versions = client.get(f"/api/v1/documents/{document['id']}/versions", headers=headers)
        assert [item["version"] for item in versions.json()] == [1, 2]

        archived = client.delete(f"/api/v1/documents/{document['id']}", headers=headers)
        assert archived.status_code == 204

        bad = client.post(
            "/api/v1/documents/upload",
            headers=headers,
            files={"file": ("payload.exe", b"MZ", "application/octet-stream")},
            data={"title": "Bad"},
        )
        assert bad.status_code in {400, 415}


def test_rest_connector_rejects_private_networks_by_default() -> None:
    with pytest.raises(BadRequestError):
        asyncio.run(validate_outbound_url("http://127.0.0.1:8080/events", allow_private=False))


def test_rest_connector_fetches_and_normalizes_local_json() -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            payload = {
                "data": [
                    {
                        "id": "evt-1",
                        "title": "Line stopped",
                        "description": "Safety curtain opened",
                        "occurred_at": "2026-01-01T10:00:00Z",
                        "priority": "high",
                    }
                ]
            }
            body = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:  # noqa: ANN002
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        registry = build_connector_registry()
        connector = registry.require("rest")
        assert connector.operational is True
        context = build_context(
            organization_id="org-1",
            connector_id="conn-1",
            config={
                "base_url": f"http://127.0.0.1:{server.server_port}",
                "path": "/events",
                "records_path": "data",
                "event_type": "rest.record",
            },
            allow_private_networks=True,
            allow_insecure_http=True,
        )
        result = asyncio.run(connector.fetch(context))
        assert len(result.records) == 1
        normalized = connector.normalize(context, result.records[0])
        assert normalized.title == "Line stopped"
        assert normalized.priority.value == "high"
        assert normalized.source_record_id == "evt-1"
    finally:
        server.shutdown()
        thread.join(timeout=2)


async def test_demo_seed_is_idempotent_and_login_works(
    settings: Settings, db_session: AsyncSession, tmp_path
) -> None:
    scoped = build_settings(document_storage_path=str(tmp_path))
    first = await seed_demo(db_session, settings=scoped)
    second = await seed_demo(db_session, settings=scoped)
    assert first == second

    with _client(scoped) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "owner@humisense.demo", "password": DEMO_PASSWORD},
        )
        assert login.status_code == 200, login.text
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        connectors = client.get("/api/v1/connectors", headers=headers)
        assert connectors.status_code == 200
        assert len(connectors.json()) >= 3
        documents = client.get("/api/v1/documents", headers=headers)
        assert documents.status_code == 200
        assert any("SIMULATED" in item["title"] for item in documents.json())
        work = client.get("/api/v1/work-items", headers=headers)
        assert work.status_code == 200
        assert len(work.json()) == 5


def test_demo_seed_refuses_production(db_session: AsyncSession) -> None:
    production = build_settings(
        environment="production",
        allowed_hosts=["brain.example.com"],
        cookie_secure=True,
    )
    with pytest.raises(BadRequestError):
        asyncio.run(seed_demo(db_session, settings=production))
