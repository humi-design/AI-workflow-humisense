"""End-to-end authentication, session and authorization tests."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import ForbiddenError
from app.models.auth import AuthSession
from app.models.enums import MembershipStatus
from app.models.membership import OrganizationMembership
from app.repositories.base import utcnow
from app.repositories.identity import UserRoleRepository
from app.repositories.membership import MembershipRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.user import UserRepository
from app.schemas.auth import MembershipUpdate
from app.security import create_access_token, create_refresh_token, hash_token
from app.security.passwords import hash_password
from app.services.auth import AuthService
from app.services.permissions import ensure_default_roles

PASSWORD = "correct-horse-battery-staple"


def _register(
    client: TestClient, *, slug: str | None = None, email: str | None = None
) -> dict:
    suffix = slug or f"auth-{uuid.uuid4().hex[:10]}"
    response = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": f"Org {suffix}",
            "organization_slug": suffix,
            "email": email or f"owner@{suffix}.example.com",
            "password": PASSWORD,
            "full_name": "Owner",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _user_with_role(
    db_session: AsyncSession, *, slug: str, role_slug: str
) -> tuple[str, str, str, str]:
    org = await OrganizationRepository(db_session).create(name=slug, slug=slug)
    user = await UserRepository(db_session).create(
        organization_id=org.id,
        email=f"member@{slug}.example.com",
        hashed_password=hash_password(PASSWORD),
    )
    await MembershipRepository(db_session).add(
        OrganizationMembership(
            organization_id=org.id,
            user_id=user.id,
            status=MembershipStatus.ACTIVE,
        )
    )
    roles = await ensure_default_roles(db_session, organization_id=org.id)
    await UserRoleRepository(db_session).assign(
        organization_id=org.id, user_id=user.id, role_id=roles[role_slug].id
    )
    await db_session.commit()
    return org.id, user.id, user.email, PASSWORD


async def _session_headers(
    db_session: AsyncSession, settings: Settings, *, user_id: str, org_id: str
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
    return _headers(token)


def test_registration_login_and_principal(client: TestClient) -> None:
    registered = _register(client)
    assert registered["roles"] == ["owner"]
    assert "organization.manage" in registered["permissions"]
    token = registered["access_token"]

    me = client.get("/api/v1/auth/me", headers=_headers(token))
    assert me.status_code == 200, me.text
    assert me.json()["user"]["email"].startswith("owner@")
    assert me.json()["organization"]["id"] == registered["organization"]["id"]

    bad = client.post(
        "/api/v1/auth/login",
        json={"email": registered["user"]["email"], "password": "wrong-password"},
    )
    assert bad.status_code == 401

    good = client.post(
        "/api/v1/auth/login",
        json={"email": registered["user"]["email"], "password": PASSWORD},
    )
    assert good.status_code == 200, good.text
    assert good.json()["access_token"]


async def test_expired_access_token_is_rejected(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org_id, user_id, _, _ = await _user_with_role(
        db_session, slug="expired-token", role_slug="member"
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
        session_id=session.id,
        expires_delta=timedelta(seconds=-10),
        settings=settings,
    )
    response = client.get("/api/v1/auth/me", headers=_headers(token))
    assert response.status_code == 401


def test_refresh_rotation_and_reuse_detection(
    client: TestClient, settings: Settings
) -> None:
    registered = _register(client)
    old_refresh = client.cookies.get(settings.refresh_cookie_name)
    old_access = registered["access_token"]
    csrf = registered["csrf_token"]
    assert old_refresh

    rotated = client.post(
        "/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf}
    )
    assert rotated.status_code == 200, rotated.text
    new_refresh = client.cookies.get(settings.refresh_cookie_name)
    assert new_refresh and new_refresh != old_refresh

    # Rotation invalidates the old access token because its session was replaced.
    assert (
        client.get("/api/v1/auth/me", headers=_headers(old_access)).status_code
        == 401
    )

    # Replaying an old refresh token revokes the entire family.
    client.cookies.set(
        settings.refresh_cookie_name, old_refresh, path="/api/v1/auth"
    )
    reused = client.post(
        "/api/v1/auth/refresh", headers={"X-CSRF-Token": rotated.json()["csrf_token"]}
    )
    assert reused.status_code == 401

    client.cookies.set(
        settings.refresh_cookie_name, new_refresh, path="/api/v1/auth"
    )
    family_revoked = client.post(
        "/api/v1/auth/refresh", headers={"X-CSRF-Token": rotated.json()["csrf_token"]}
    )
    assert family_revoked.status_code == 401


def test_logout_revokes_access_and_refresh_tokens(
    client: TestClient, settings: Settings
) -> None:
    registered = _register(client)
    token = registered["access_token"]
    csrf = registered["csrf_token"]
    assert client.post(
        "/api/v1/auth/logout",
        headers={**_headers(token), "X-CSRF-Token": csrf},
    ).status_code == 200
    assert client.get("/api/v1/auth/me", headers=_headers(token)).status_code == 401
    assert client.post(
        "/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf}
    ).status_code in {401, 403}


async def test_disabled_user_and_membership_are_rejected(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org_id, user_id, email, password = await _user_with_role(
        db_session, slug="disabled-principal", role_slug="member"
    )
    headers = await _session_headers(
        db_session, settings, user_id=user_id, org_id=org_id
    )

    user = await UserRepository(db_session).get_global(user_id)
    assert user is not None
    user.is_active = False
    await db_session.commit()
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        ).status_code
        == 401
    )

    user.is_active = True
    await db_session.commit()
    membership = await MembershipRepository(db_session).get_by_org_user(
        organization_id=org_id, user_id=user_id
    )
    assert membership is not None
    membership.status = MembershipStatus.SUSPENDED
    await db_session.commit()
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 403
    assert (
        client.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        ).status_code
        == 401
    )


async def test_cross_tenant_access_is_denied(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    first = _register(client)
    second = _register(client)
    created = client.post(
        "/api/v1/work-items",
        headers=_headers(second["access_token"]),
        json={"source": "email", "source_record_id": "TENANT-B", "title": "B item"},
    )
    assert created.status_code == 201, created.text
    denied = client.get(
        f"/api/v1/work-items/{created.json()['id']}",
        headers=_headers(first["access_token"]),
    )
    assert denied.status_code == 404


async def test_unauthorized_approval_and_connector_management(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    org_id, user_id, _, _ = await _user_with_role(
        db_session, slug="unauthorized-actions", role_slug="member"
    )
    headers = await _session_headers(
        db_session, settings, user_id=user_id, org_id=org_id
    )
    assert (
        client.post(
            "/api/v1/approvals/not-a-real-approval/decision",
            headers=headers,
            json={"status": "approved"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/connectors",
            headers=headers,
            json={"name": "Unauthorized", "connector_type": "csv"},
        ).status_code
        == 403
    )


async def test_organization_switching_is_membership_checked(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    first = _register(client)
    user_id = first["user"]["id"]
    other_org = await OrganizationRepository(db_session).create(
        name="Second Org", slug=f"second-{uuid.uuid4().hex[:8]}"
    )
    await MembershipRepository(db_session).add(
        OrganizationMembership(
            organization_id=other_org.id,
            user_id=user_id,
            status=MembershipStatus.ACTIVE,
        )
    )
    roles = await ensure_default_roles(db_session, organization_id=other_org.id)
    await UserRoleRepository(db_session).assign(
        organization_id=other_org.id, user_id=user_id, role_id=roles["member"].id
    )
    await db_session.commit()

    switched = client.post(
        "/api/v1/auth/switch-organization",
        headers=_headers(first["access_token"]),
        json={"organization_id": other_org.id},
    )
    assert switched.status_code == 200, switched.text
    assert switched.json()["organization"]["id"] == other_org.id
    assert (
        client.get(
            "/api/v1/auth/me", headers=_headers(first["access_token"])
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/v1/auth/me", headers=_headers(switched.json()["access_token"])
        ).json()["organization"]["id"]
        == other_org.id
    )


async def test_password_reset_revokes_sessions_and_changes_password(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    registered = _register(client)
    user_id = registered["user"]["id"]
    service = AuthService(db_session, settings=settings)
    issued = await service.request_password_reset(email=registered["user"]["email"])
    assert issued
    raw = issued[0][1]
    await db_session.commit()
    confirm = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": raw, "new_password": "new-correct-horse-battery"},
    )
    assert confirm.status_code == 200, confirm.text
    replay = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": raw, "new_password": "another-correct-horse"},
    )
    assert replay.status_code == 400
    assert (
        client.get(
            "/api/v1/auth/me", headers=_headers(registered["access_token"])
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={
                "email": registered["user"]["email"],
                "password": "new-correct-horse-battery",
            },
        ).status_code
        == 200
    )
    user = await UserRepository(db_session).get_global(user_id)
    assert user is not None
    assert user.hashed_password


def test_registration_rejects_email_used_by_another_organization(
    client: TestClient,
) -> None:
    _register(client, slug="email-first", email="identity@example.com")
    duplicate = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": "Email Second",
            "organization_slug": "email-second",
            "email": "identity@example.com",
            "password": PASSWORD,
        },
    )
    assert duplicate.status_code == 409


async def test_invitation_acceptance_creates_active_membership(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    registered = _register(client)
    owner = await UserRepository(db_session).get_global(registered["user"]["id"])
    assert owner is not None
    service = AuthService(db_session, settings=settings)
    from app.schemas.auth import InvitationCreate

    invitation, raw = await service.invite_member(
        organization_id=registered["organization"]["id"],
        payload=InvitationCreate(email="invitee@example.com"),
        invited_by_user_id=owner.id,
    )
    assert invitation.status == "pending"
    await db_session.commit()
    accepted = client.post(
        "/api/v1/auth/invitations/accept",
        json={
            "token": raw,
            "password": "invitee-correct-horse",
            "full_name": "Invitee",
        },
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["organization"]["id"] == registered["organization"]["id"]
    memberships = accepted.json()["memberships"]
    assert any(item["user_id"] == accepted.json()["user"]["id"] for item in memberships)
    replay = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": raw, "password": "invitee-correct-horse"},
    )
    assert replay.status_code == 400


async def test_existing_user_can_accept_invitation_to_second_organization(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    first = _register(client, slug="invite-first", email="shared@example.com")
    second = _register(client, slug="invite-second", email="owner2@example.com")
    second_owner = await UserRepository(db_session).get_global(second["user"]["id"])
    assert second_owner is not None
    service = AuthService(db_session, settings=settings)
    from app.schemas.auth import InvitationCreate

    invitation, raw = await service.invite_member(
        organization_id=second["organization"]["id"],
        payload=InvitationCreate(email="shared@example.com"),
        invited_by_user_id=second_owner.id,
    )
    assert invitation.status == "pending"
    await db_session.commit()

    denied = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": raw, "password": "wrong-password"},
    )
    assert denied.status_code == 401

    accepted = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": raw, "password": PASSWORD},
    )
    assert accepted.status_code == 200, accepted.text
    body = accepted.json()
    assert body["user"]["id"] == first["user"]["id"]
    assert body["organization"]["id"] == second["organization"]["id"]
    assert {item["organization_id"] for item in body["memberships"]} == {
        first["organization"]["id"],
        second["organization"]["id"],
    }
    switched_login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "shared@example.com",
            "password": PASSWORD,
            "organization_slug": "invite-second",
        },
    )
    assert switched_login.status_code == 200, switched_login.text
    assert switched_login.json()["organization"]["id"] == second["organization"]["id"]


async def test_admin_cannot_escalate_to_owner_or_manage_owner(
    client: TestClient, settings: Settings, db_session: AsyncSession
) -> None:
    registered = _register(client, slug="role-guard")
    org_id = registered["organization"]["id"]
    owner_id = registered["user"]["id"]
    admin = await UserRepository(db_session).create(
        organization_id=org_id,
        email="admin@role-guard.example.com",
        hashed_password=hash_password(PASSWORD),
    )
    await MembershipRepository(db_session).add(
        OrganizationMembership(
            organization_id=org_id,
            user_id=admin.id,
            status=MembershipStatus.ACTIVE,
        )
    )
    roles = await ensure_default_roles(db_session, organization_id=org_id)
    await UserRoleRepository(db_session).assign(
        organization_id=org_id, user_id=admin.id, role_id=roles["admin"].id
    )
    await db_session.commit()
    owner_membership = await MembershipRepository(db_session).get_by_org_user(
        organization_id=org_id, user_id=owner_id
    )
    admin_membership = await MembershipRepository(db_session).get_by_org_user(
        organization_id=org_id, user_id=admin.id
    )
    assert owner_membership is not None and admin_membership is not None

    service = AuthService(db_session, settings=settings)
    with pytest.raises(ForbiddenError):
        await service.assign_membership_role(
            organization_id=org_id,
            membership_id=admin_membership.id,
            role_id=roles["owner"].id,
            actor_user_id=admin.id,
        )
    with pytest.raises(ForbiddenError):
        await service.assign_membership_role(
            organization_id=org_id,
            membership_id=admin_membership.id,
            role_id=roles["superadmin"].id,
            actor_user_id=admin.id,
        )
    with pytest.raises(ForbiddenError):
        await service.update_membership(
            organization_id=org_id,
            membership_id=owner_membership.id,
            payload=MembershipUpdate(status=MembershipStatus.SUSPENDED),
            actor_user_id=admin.id,
        )
