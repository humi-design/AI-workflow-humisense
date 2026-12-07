"""Explicit tenant context.

Rule: an organization id is only trusted when it is derived from a verified
credential (for example a validated JWT). Header names listed below are
explicitly *not* read anywhere in the application.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.core.errors import ForbiddenError

UNTRUSTED_TENANT_HEADERS = frozenset(
    {"x-organization-id", "x-org-id", "x-tenant-id", "x-organization", "organization-id"}
)


@dataclass(frozen=True, slots=True)
class Principal:
    """Authenticated caller. Built from verified credentials only."""

    user_id: str
    organization_id: str
    roles: tuple[str, ...] = field(default_factory=tuple)
    permissions: tuple[str, ...] = field(default_factory=tuple)
    session_id: str | None = None
    membership_id: str | None = None
    token_jti: str | None = None
    token_exp: int | None = None
    is_platform_admin: bool = False

    def __post_init__(self) -> None:
        if not self.user_id:
            raise ValueError("user_id is required")
        if not self.organization_id:
            raise ValueError("organization_id is required")

    def has_role(self, role: str) -> bool:
        return role in self.roles

    def has_permission(self, permission: str) -> bool:
        return permission in self.permissions


def ensure_organization_access(principal: Principal, resource_organization_id: str) -> None:
    """Raise 403 when a principal targets another tenant's data."""
    if not resource_organization_id or principal.organization_id != resource_organization_id:
        raise ForbiddenError("The resource belongs to another organization.")
