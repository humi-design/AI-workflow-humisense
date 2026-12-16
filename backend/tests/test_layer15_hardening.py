"""Layer 15 production-hardening regression tests."""

from __future__ import annotations

import logging
import sys

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application import create_app
from app.core.errors import BadRequestError, NotFoundError
from app.core.logging import JsonFormatter, redact_text
from app.models.enums import MembershipStatus
from app.models.membership import OrganizationMembership
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.user import UserRepository
from app.schemas.ai_platform import LLMCompleteRequest
from app.services.llm_gateway import LLMProviderService
from app.services.validation import require_user
from app.workforce.registry import tool_spec, validate_tool_arguments
from tests.conftest import build_settings


def test_oversized_content_length_is_rejected() -> None:
    settings = build_settings(max_request_bytes=2048, document_max_bytes=1024)
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        response = client.post(
            "/api/v1/auth/login",
            content=b"x" * 4096,
            headers={"content-type": "application/json"},
        )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_oversized_chunked_body_is_rejected() -> None:
    settings = build_settings(max_request_bytes=2048, document_max_bytes=1024)
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        response = client.post(
            "/api/v1/auth/login",
            content=iter([b"{" + b"x" * 1024, b"x" * 1024, b"x" * 1024]),
            headers={"content-type": "application/json"},
        )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_metrics_is_not_anonymous_in_production() -> None:
    settings = build_settings(
        environment="production",
        allowed_hosts=["api.humisense.test"],
        cookie_secure=True,
    )
    with TestClient(
        create_app(settings),
        base_url="http://api.humisense.test",
        raise_server_exceptions=False,
    ) as client:
        assert client.get("/metrics").status_code == 404


def test_log_redaction_removes_common_credentials() -> None:
    raw = (
        "connect mysql+aiomysql://user:super-secret@db.local/app "
        "Authorization: Bearer abcdefghijklmnop "
        "api_key=sk-abcdefghijklmnopqrstuvwxyz "
        "password=hunter2"
    )
    cleaned = redact_text(raw)
    for value in ("super-secret", "abcdefghijklmnop", "sk-abcdefghijklmnopqrstuvwxyz", "hunter2"):
        assert value not in cleaned
    assert "[redacted]" in cleaned


def test_json_formatter_redacts_exception_text() -> None:
    try:
        raise RuntimeError("mysql+aiomysql://user:super-secret@db.local/app")
    except RuntimeError:
        exc_info = sys.exc_info()
    record = logging.LogRecord(
        name="test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="request failed",
        args=(),
        exc_info=exc_info,
    )
    record.service = "test"
    record.environment = "test"
    payload = JsonFormatter().format(record)
    assert "request failed" in payload
    assert "super-secret" not in payload


def test_tool_arguments_are_validated_against_the_registry_schema() -> None:
    spec = tool_spec("read_task")
    assert spec is not None
    with pytest.raises(BadRequestError):
        validate_tool_arguments(spec, {})
    validate_tool_arguments(spec, {"task_id": "task-1"})
    with pytest.raises(BadRequestError):
        validate_tool_arguments(spec, {"task_id": 123})


def test_llm_json_schema_is_bounded() -> None:
    with pytest.raises(ValidationError):
        LLMCompleteRequest(
            messages=[{"role": "user", "content": "hello"}],
            json_schema={"type": "object", "description": "x" * 50_001},
        )
    nested: dict[str, object] = {"type": "object"}
    cursor = nested
    for _ in range(14):
        child: dict[str, object] = {"type": "object"}
        cursor["properties"] = {"child": child}
        cursor = child
    with pytest.raises(ValidationError):
        LLMCompleteRequest(
            messages=[{"role": "user", "content": "hello"}],
            json_schema=nested,
        )


@pytest.mark.asyncio
async def test_llm_provider_rejects_private_and_plain_http_base_urls(
    db_session: AsyncSession,
) -> None:
    organization = await OrganizationRepository(db_session).create(name="Layer15", slug="layer15")
    service = LLMProviderService(db_session, settings=build_settings())
    with pytest.raises(BadRequestError):
        await service.create(
            organization_id=organization.id,
            provider="openai",
            model="gpt-4o-mini",
            api_key="test-key",
            base_url="https://127.0.0.1/v1",
        )
    with pytest.raises(BadRequestError):
        await service.create(
            organization_id=organization.id,
            provider="openai",
            model="gpt-4o-mini",
            api_key="test-key",
            base_url="http://example.com/v1",
        )


@pytest.mark.asyncio
async def test_require_user_accepts_active_cross_organization_membership(
    db_session: AsyncSession,
) -> None:
    home = await OrganizationRepository(db_session).create(name="Home", slug="home")
    other = await OrganizationRepository(db_session).create(name="Other", slug="other")
    user = await UserRepository(db_session).create(
        organization_id=home.id,
        email="shared@example.test",
        hashed_password="hash",
    )
    memberships = MembershipRepository(db_session)
    await memberships.add(
        OrganizationMembership(
            organization_id=other.id,
            user_id=user.id,
            status=MembershipStatus.ACTIVE,
        )
    )

    assert (await require_user(db_session, organization_id=other.id, user_id=user.id)) is user
    with pytest.raises(NotFoundError):
        await require_user(db_session, organization_id=home.id, user_id="missing-user")

    membership = await memberships.get_by_org_user(organization_id=other.id, user_id=user.id)
    assert membership is not None
    membership.status = MembershipStatus.SUSPENDED
    await db_session.flush()
    with pytest.raises(NotFoundError):
        await require_user(db_session, organization_id=other.id, user_id=user.id)
