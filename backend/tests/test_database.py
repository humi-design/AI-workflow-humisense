"""MySQL, migration and repository isolation tests."""

from __future__ import annotations

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import Database
from app.models.organization import Organization
from app.repositories.organization import OrganizationRepository
from app.repositories.user import UserRepository


async def test_database_ping(database: Database) -> None:
    await database.ping()


def test_alembic_head_is_applied(sync_engine, alembic_config: Config) -> None:
    script = ScriptDirectory.from_config(alembic_config)
    head = script.get_current_head()
    with sync_engine.connect() as connection:
        applied = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert applied == head


async def test_repository_creates_organization_and_user(db_session: AsyncSession) -> None:
    org_repo = OrganizationRepository(db_session)
    user_repo = UserRepository(db_session)

    organization = await org_repo.create(name="Acme", slug="acme")
    user = await user_repo.create(
        organization_id=organization.id,
        email="engineer@acme.test",
        hashed_password="not-a-real-hash",
        full_name="Ada Engineer",
    )

    assert organization.id
    assert organization.created_at is not None
    assert user.organization_id == organization.id
    assert await user_repo.count(organization_id=organization.id) == 1
    assert (await user_repo.get_by_email(
        organization_id=organization.id, email="engineer@acme.test"
    )) is not None


async def test_tenant_isolation_between_organizations(db_session: AsyncSession) -> None:
    org_repo = OrganizationRepository(db_session)
    user_repo = UserRepository(db_session)

    org_a = await org_repo.create(name="Alpha", slug="alpha")
    org_b = await org_repo.create(name="Beta", slug="beta")
    user_a = await user_repo.create(
        organization_id=org_a.id,
        email="shared@example.test",
        hashed_password="hash",
    )
    user_b = await user_repo.create(
        organization_id=org_b.id,
        email="shared@example.test",
        hashed_password="hash",
    )

    # The same email can exist in two tenants.
    assert user_a.id != user_b.id
    assert await user_repo.get_by_email(
        organization_id=org_a.id, email="shared@example.test"
    ) is user_a
    assert await user_repo.get_by_email(
        organization_id=org_b.id, email="shared@example.test"
    ) is user_b

    # Cross-tenant reads return nothing.
    assert await user_repo.get(organization_id=org_b.id, entity_id=user_a.id) is None
    assert await user_repo.count(organization_id=org_a.id) == 1
    assert await user_repo.count(organization_id=org_b.id) == 1

    listed = await user_repo.list(organization_id=org_a.id)
    assert [item.id for item in listed] == [user_a.id]


async def test_duplicate_email_in_same_organization_is_rejected(
    db_session: AsyncSession,
) -> None:
    org_repo = OrganizationRepository(db_session)
    user_repo = UserRepository(db_session)
    organization = await org_repo.create(name="Gamma", slug="gamma")
    await user_repo.create(
        organization_id=organization.id,
        email="dup@example.test",
        hashed_password="hash",
    )
    with pytest.raises(IntegrityError):
        await user_repo.create(
            organization_id=organization.id,
            email="dup@example.test",
            hashed_password="hash",
        )
    await db_session.rollback()


async def test_repository_requires_organization_scope(db_session: AsyncSession) -> None:
    user_repo = UserRepository(db_session)
    with pytest.raises(ValueError):
        await user_repo.count(organization_id="")


async def test_organization_lookup_by_slug(db_session: AsyncSession) -> None:
    repo = OrganizationRepository(db_session)
    created = await repo.create(name="Delta Works", slug="delta-works")
    found = await repo.get_by_slug("delta-works")
    assert found is not None
    assert found.id == created.id


async def test_organization_delete_cascades_users(db_session: AsyncSession) -> None:
    org_repo = OrganizationRepository(db_session)
    user_repo = UserRepository(db_session)
    organization = await org_repo.create(name="Epsilon", slug="epsilon")
    await user_repo.create(
        organization_id=organization.id,
        email="cascade@example.test",
        hashed_password="hash",
    )
    await db_session.commit()

    await org_repo.delete(organization)
    await db_session.commit()

    remaining = (
        await db_session.execute(select(Organization).where(Organization.id == organization.id))
    ).scalar_one_or_none()
    assert remaining is None
    assert await user_repo.count(organization_id=organization.id) == 0
