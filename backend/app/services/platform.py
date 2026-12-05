"""Platform administration: a separate, explicitly provisioned boundary."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError
from app.models.enums import OrganizationStatus
from app.models.organization import Organization
from app.models.security import OrganizationLifecycleEvent
from app.repositories.auth import AuthSessionRepository
from app.repositories.base import utcnow
from app.repositories.security import OrganizationLifecycleRepository
from app.services.operations import AuditService
from app.services.security import SecurityEventService


class PlatformService:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.sessions = AuthSessionRepository(session)
        self.lifecycle = OrganizationLifecycleRepository(session)
        self.audit = AuditService(session)
        self.events = SecurityEventService(session, settings=settings)

    async def list_organizations(
        self, *, limit: int = 100, offset: int = 0
    ) -> list[Organization]:
        stmt = (
            select(Organization)
            .order_by(Organization.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def transition(
        self,
        *,
        organization_id: str,
        action: str,
        actor_user_id: str,
        reason: str | None = None,
    ) -> Organization:
        organization = await self.session.get(Organization, organization_id)
        if organization is None:
            raise NotFoundError("The organization was not found.")
        target = {
            "suspend": OrganizationStatus.SUSPENDED,
            "archive": OrganizationStatus.ARCHIVED,
            "activate": OrganizationStatus.ACTIVE,
            "reactivate": OrganizationStatus.ACTIVE,
        }.get(action)
        if target is None:
            raise ConflictError("The lifecycle action is not supported.")
        if organization.status == target:
            raise ConflictError("The organization is already in that state.")
        if organization.status == OrganizationStatus.ARCHIVED and action not in {
            "reactivate",
            "activate",
        }:
            raise ConflictError("An archived organization must be reactivated first.")
        previous = organization.status
        organization.status = target
        organization.is_active = target == OrganizationStatus.ACTIVE
        organization.archived_at = (
            utcnow() if target == OrganizationStatus.ARCHIVED else None
        )
        await self.session.flush()
        await self.lifecycle.add(
            OrganizationLifecycleEvent(
                organization_id=organization.id,
                actor_user_id=actor_user_id,
                action=action,
                from_status=previous.value,
                to_status=target.value,
                reason=reason,
            )
        )
        if target != OrganizationStatus.ACTIVE:
            await self.sessions.revoke_all_for_organization(
                organization.id, reason=f"organization_{action}"
            )
        await self.audit.record(
            organization_id=None,
            action=f"platform.organization.{action}",
            entity_type="organization",
            entity_id=organization.id,
            actor_user_id=actor_user_id,
            before={"status": previous.value},
            after={"status": target.value, "reason": reason},
        )
        await self.events.record(
            event_type=f"platform.organization.{action}",
            organization_id=organization.id,
            severity="warning" if target != OrganizationStatus.ACTIVE else "info",
            metadata={"from_status": previous.value, "to_status": target.value},
        )
        return organization

    async def history(
        self, *, organization_id: str
    ) -> list[OrganizationLifecycleEvent]:
        organization = await self.session.get(Organization, organization_id)
        if organization is None:
            raise NotFoundError("The organization was not found.")
        return await self.lifecycle.list_for_org(organization_id=organization_id)
