"""Platform administration contracts (organization lifecycle only)."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.models.enums import OrganizationStatus
from app.schemas.common import APIModel


class PlatformOrganizationRead(APIModel):
    id: str
    name: str
    slug: str
    status: OrganizationStatus
    is_active: bool
    archived_at: datetime | None = None
    created_at: datetime


class LifecycleTransitionRequest(APIModel):
    reason: str | None = Field(default=None, max_length=500)


class LifecycleEventRead(APIModel):
    id: str
    organization_id: str
    actor_user_id: str | None = None
    action: str
    from_status: str | None = None
    to_status: str
    reason: str | None = None
    created_at: datetime
