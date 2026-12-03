"""Role and permission contracts."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.common import APIModel


class PermissionRead(APIModel):
    id: str
    code: str
    name: str
    description: str | None = None
    category: str
    created_at: datetime


class PermissionCreate(APIModel):
    code: str = Field(min_length=3, max_length=120)
    name: str = Field(min_length=1, max_length=160)
    description: str | None = None
    category: str = Field(default="general", max_length=80)


class RoleCreate(APIModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    description: str | None = None
    permission_codes: list[str] = Field(default_factory=list)


class RoleRead(APIModel):
    id: str
    organization_id: str
    name: str
    slug: str
    description: str | None = None
    is_system: bool
    created_at: datetime
    updated_at: datetime


class RoleAssignmentCreate(APIModel):
    role_id: str


class UserRoleRead(APIModel):
    organization_id: str
    user_id: str
    role_id: str
