"""Layer 05A security, MFA, email outbox and platform lifecycle tests."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.email.provider import OutgoingEmail
from app.models.email import EmailOutbox
from app.models.enums import EmailOutboxStatus
from app.models.organization import Organization
from app.models.user import User
from app.repositories.base import utcnow
from app.security.mfa import generate_totp
from app.security.tokens import decode_mfa_challenge_token
from app.services.email import EmailDispatcher
from tests.test_auth import PASSWORD, _headers, _register


def _step_up(client: TestClient, access: str) -> str:
    response = client.post(
        "/api/v1/auth/step-up",
        json={"password": PASSWORD},
        headers=_headers(access),
    )
    assert response.status_code == 200, response.text
    return response.json()["step_up_token"]


def _stepped_headers(client: TestClient, access: str) -> dict[str, str]:
    return {**_headers(access), "X-Step-Up-Token": _step_up(client, access)}


async def _set_org_mfa_required(
    db_session: AsyncSession, *, organization_id: str
) -> None:
    organization = await db_session.get(Organization, organization_id)
    assert organization is not None
    organization.mfa_required = True
    await db_session.commit()


@pytest.mark.asyncio
async def test_registration_queues_email_outbox(
    client: TestClient, db_session: AsyncSession
) -> None:
    registered = _register(client, slug=f"mail-{uuid.uuid4().hex[:8]}")
    assert registered["email_status"] == "pending"
    assert registered["email_outbox_id"]

    count = await db_session.scalar(select(func.count(EmailOutbox.id)))
    assert count == 1
    outbox = await db_session.scalar(select(EmailOutbox))
    assert outbox is not None
    assert outbox.recipient_email == registered["user"]["email"]
    assert outbox.status.value == "pending"


@pytest.mark.asyncio
async def test_mfa_enrollment_challenge_and_one_time_replay(
    client: TestClient, settings: Settings
) -> None:
    registered = _register(client, slug=f"mfa-{uuid.uuid4().hex[:8]}")
    access = registered["access_token"]
    assert registered["mfa_enabled"] is False

    enroll = client.post(
        "/api/v1/auth/mfa/enroll",
        json={"password": PASSWORD},
        headers=_headers(access),
    )
    assert enroll.status_code == 200, enroll.text
    secret = enroll.json()["secret"]
    assert enroll.json()["otpauth_uri"].startswith("otpauth://totp/")

    activate = client.post(
        "/api/v1/auth/mfa/activate",
        json={"code": generate_totp(secret)},
        headers=_headers(access),
    )
    assert activate.status_code == 200, activate.text
    recovery_codes = activate.json()["recovery_codes"]
    assert len(recovery_codes) >= 5

    me = client.get("/api/v1/auth/me", headers=_headers(access))
    assert me.status_code == 200, me.text
    assert me.json()["mfa_enabled"] is True

    login = client.post(
        "/api/v1/auth/login",
        json={"email": registered["user"]["email"], "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    body = login.json()
    assert body["mfa_required"] is True
    assert "access_token" not in body
    payload = decode_mfa_challenge_token(body["mfa_token"], settings)
    assert payload.typ == "mfa"

    verify = client.post(
        "/api/v1/auth/mfa/verify",
        json={"mfa_token": body["mfa_token"], "code": generate_totp(secret)},
    )
    assert verify.status_code == 200, verify.text
    assert verify.json()["access_token"]

    replay = client.post(
        "/api/v1/auth/mfa/verify",
        json={"mfa_token": body["mfa_token"], "code": generate_totp(secret)},
    )
    assert replay.status_code == 401


@pytest.mark.asyncio
async def test_mfa_recovery_code_is_single_use(client: TestClient) -> None:
    registered = _register(client, slug=f"mfa-recovery-{uuid.uuid4().hex[:8]}")
    access = registered["access_token"]
    enroll = client.post(
        "/api/v1/auth/mfa/enroll",
        json={"password": PASSWORD},
        headers=_headers(access),
    )
    assert enroll.status_code == 200, enroll.text
    secret = enroll.json()["secret"]
    activate = client.post(
        "/api/v1/auth/mfa/activate",
        json={"code": generate_totp(secret)},
        headers=_headers(access),
    )
    assert activate.status_code == 200, activate.text
    recovery_code = activate.json()["recovery_codes"][0]

    login = client.post(
        "/api/v1/auth/login",
        json={"email": registered["user"]["email"], "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    verified = client.post(
        "/api/v1/auth/mfa/verify",
        json={"mfa_token": login.json()["mfa_token"], "recovery_code": recovery_code},
    )
    assert verified.status_code == 200, verified.text

    second_login = client.post(
        "/api/v1/auth/login",
        json={"email": registered["user"]["email"], "password": PASSWORD},
    )
    replay = client.post(
        "/api/v1/auth/mfa/verify",
        json={
            "mfa_token": second_login.json()["mfa_token"],
            "recovery_code": recovery_code,
        },
    )
    assert replay.status_code == 401


@pytest.mark.asyncio
async def test_organization_mfa_policy_blocks_non_enrolled_access(
    client: TestClient, db_session: AsyncSession
) -> None:
    registered = _register(client, slug=f"policy-{uuid.uuid4().hex[:8]}")
    access = registered["access_token"]
    await _set_org_mfa_required(
        db_session, organization_id=registered["organization"]["id"]
    )

    blocked = client.get("/api/v1/work-items", headers=_headers(access))
    assert blocked.status_code == 403, blocked.text
    assert "verification" in blocked.json()["error"]["message"].lower()

    enroll = client.post(
        "/api/v1/auth/mfa/enroll",
        json={"password": PASSWORD},
        headers=_headers(access),
    )
    assert enroll.status_code == 200, enroll.text
    secret = enroll.json()["secret"]
    activate = client.post(
        "/api/v1/auth/mfa/activate",
        json={"code": generate_totp(secret)},
        headers=_headers(access),
    )
    assert activate.status_code == 200, activate.text

    allowed = client.get("/api/v1/work-items", headers=_headers(access))
    assert allowed.status_code == 200, allowed.text


@pytest.mark.asyncio
async def test_platform_lifecycle_suspends_tenant_and_revokes_sessions(
    client: TestClient, db_session: AsyncSession
) -> None:
    first = _register(client, slug=f"platform-a-{uuid.uuid4().hex[:8]}")
    second = _register(client, slug=f"platform-b-{uuid.uuid4().hex[:8]}")

    admin = await db_session.get(User, first["user"]["id"])
    assert admin is not None
    admin.is_superuser = True
    await db_session.commit()

    listed = client.get(
        "/api/v1/platform/organizations", headers=_headers(first["access_token"])
    )
    assert listed.status_code == 200, listed.text
    assert len(listed.json()) == 2

    suspended = client.post(
        f"/api/v1/platform/organizations/{second['organization']['id']}/suspend",
        json={"reason": "security review"},
        headers=_stepped_headers(client, first["access_token"]),
    )
    assert suspended.status_code == 200, suspended.text
    assert suspended.json()["status"] == "suspended"

    blocked = client.get(
        "/api/v1/auth/me", headers=_headers(second["access_token"])
    )
    assert blocked.status_code in {401, 403}

    history = client.get(
        f"/api/v1/platform/organizations/{second['organization']['id']}/history",
        headers=_headers(first["access_token"]),
    )
    assert history.status_code == 200, history.text
    assert history.json()[0]["action"] == "suspend"

    non_admin = client.get(
        "/api/v1/platform/organizations", headers=_headers(second["access_token"])
    )
    assert non_admin.status_code in {401, 403}


def test_session_revocation_revokes_only_the_target(
    client: TestClient, settings: Settings
) -> None:
    registered = _register(client, slug=f"session-{uuid.uuid4().hex[:8]}")
    first_access = registered["access_token"]
    first_refresh = client.cookies.get(settings.refresh_cookie_name)
    assert first_refresh

    second = client.post("/api/v1/auth/login", json={
        "email": registered["user"]["email"],
        "password": PASSWORD,
    })
    assert second.status_code == 200, second.text
    second_access = second.json()["access_token"]
    second_session = second.json()["session_id"]

    sessions = client.get("/api/v1/auth/sessions", headers=_headers(first_access))
    assert sessions.status_code == 200, sessions.text
    assert {item["id"] for item in sessions.json()} >= {
        registered["session_id"],
        second_session,
    }

    revoked = client.delete(
        f"/api/v1/auth/sessions/{second_session}",
        headers=_headers(first_access),
    )
    assert revoked.status_code == 200, revoked.text
    assert client.get("/api/v1/auth/me", headers=_headers(second_access)).status_code == 401
    assert client.get("/api/v1/auth/me", headers=_headers(first_access)).status_code == 200


def test_passkey_registration_options_require_password(
    client: TestClient,
) -> None:
    registered = _register(client, slug=f"passkey-{uuid.uuid4().hex[:8]}")
    access = registered["access_token"]
    listed = client.get("/api/v1/auth/passkeys", headers=_headers(access))
    assert listed.status_code == 200
    assert listed.json() == []

    options = client.post(
        "/api/v1/auth/passkeys/register/options",
        json={"password": PASSWORD},
        headers=_headers(access),
    )
    assert options.status_code == 200, options.text
    body = options.json()
    assert body["challenge_id"]
    assert body["options"]["rp"]["id"] == "localhost"
    assert body["options"]["user"]["name"] == registered["user"]["email"]

    rejected = client.post(
        "/api/v1/auth/passkeys/register/options",
        json={"password": "wrong-password"},
        headers=_headers(access),
    )
    assert rejected.status_code == 401

    no_passkey = client.post(
        "/api/v1/auth/passkeys/login/options",
        json={"email": registered["user"]["email"]},
    )
    assert no_passkey.status_code == 401


def test_email_settings_and_delivery_dashboard(
    client: TestClient,
) -> None:
    registered = _register(client, slug=f"mailbox-{uuid.uuid4().hex[:8]}")
    access = registered["access_token"]
    stats = client.get(
        "/api/v1/organizations/current/email/stats", headers=_headers(access)
    )
    assert stats.status_code == 200, stats.text
    assert stats.json()["total"] >= 1

    outbox = client.get(
        "/api/v1/organizations/current/email/outbox", headers=_headers(access)
    )
    assert outbox.status_code == 200, outbox.text
    assert outbox.json()[0]["template"] == "verify_email"

    updated = client.put(
        "/api/v1/organizations/current/email",
        json={
            "smtp_enabled": True,
            "smtp_host": "smtp.example.test",
            "smtp_port": 587,
            "smtp_username": "mailer",
            "smtp_password": "tenant-smtp-password",
            "smtp_use_tls": True,
            "smtp_use_ssl": False,
            "email_from_address": "no-reply@example.com",
            "email_from_name": "Example Plant",
            "brand_name": "Example Plant",
            "brand_primary_color": "#1f6f5c",
            "brand_logo_url": "https://example.com/logo.png",
        },
        headers=_stepped_headers(client, access),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["smtp_configured"] is True
    assert updated.json()["brand_name"] == "Example Plant"
    assert updated.json()["brand_primary_color"] == "#1f6f5c"
    assert "smtp_password" not in updated.json()


class RecordingEmailProvider:
    name = "recording"

    def __init__(self) -> None:
        self.messages: list[OutgoingEmail] = []

    async def send(self, message: OutgoingEmail) -> str:
        self.messages.append(message)
        return f"recording-{len(self.messages)}"


@pytest.mark.asyncio
async def test_email_dispatcher_delivers_and_clears_context(
    client: TestClient, db_session: AsyncSession, database, settings: Settings
) -> None:
    registered = _register(client, slug=f"delivery-{uuid.uuid4().hex[:8]}")
    provider = RecordingEmailProvider()
    outbox = await db_session.scalar(select(EmailOutbox))
    assert outbox is not None
    outbox.status = EmailOutboxStatus.PENDING
    outbox.next_attempt_at = utcnow() - timedelta(seconds=1)
    await db_session.commit()

    result = await EmailDispatcher(
        database=database, settings=settings, provider=provider
    ).process_due()

    assert result.sent == 1
    assert len(provider.messages) == 1
    assert provider.messages[0].recipient == registered["user"]["email"]
    assert provider.messages[0].template == "verify_email"

    await db_session.refresh(outbox)
    assert outbox.status.value == "sent"
    assert outbox.provider_message_id == "recording-1"
    assert outbox.context_encrypted == ""
