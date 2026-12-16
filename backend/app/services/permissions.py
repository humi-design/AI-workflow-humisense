"""Permission catalogue and default tenant roles."""

from __future__ import annotations

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import Permission, Role
from app.repositories.identity import PermissionRepository, RoleRepository

ORGANIZATION_READ = "organization.read"
ORGANIZATION_MANAGE = "organization.manage"
USER_MANAGE = "user.manage"
ROLE_MANAGE = "role.manage"
CONNECTOR_READ = "connector.read"
CONNECTOR_MANAGE = "connector.manage"
CONNECTOR_CREDENTIALS = "connector.credentials"
WORK_READ = "work.read"
WORK_WRITE = "work.write"
APPROVAL_DECIDE = "approval.decide"
INDUSTRIAL_READ = "industrial.read"
INDUSTRIAL_WRITE = "industrial.write"
AI_READ = "ai.read"
AI_MANAGE = "ai.manage"
ML_READ = "ml.read"
ML_MANAGE = "ml.manage"
ML_OPERATE = "ml.operate"
COPILOT_READ = "copilot.read"
COPILOT_USE = "copilot.use"
COPILOT_KNOWLEDGE_MANAGE = "copilot.knowledge_manage"
COPILOT_MANAGE = "copilot.manage"
MEMORY_READ = "memory.read"
MEMORY_WRITE = "memory.write"
MEMORY_MANAGE = "memory.manage"
MEMORY_FEEDBACK = "memory.feedback"
PRODUCTION_READ = "production.read"
PRODUCTION_MANAGE = "production.manage"
OPERATIONS_MANAGE = "operations.manage"
AUDIT_READ = "audit.read"
ADMIN_ACCESS = "admin.access"

DEFAULT_PERMISSIONS: dict[str, tuple[str, str]] = {
    ORGANIZATION_READ: ("Read organization", "organization"),
    ORGANIZATION_MANAGE: ("Manage organization", "organization"),
    USER_MANAGE: ("Manage users and memberships", "organization"),
    ROLE_MANAGE: ("Manage roles and permissions", "organization"),
    CONNECTOR_READ: ("Read connectors", "connectors"),
    CONNECTOR_MANAGE: ("Manage connectors", "connectors"),
    CONNECTOR_CREDENTIALS: ("Use connector credentials", "connectors"),
    WORK_READ: ("Read work items, tasks and conversations", "work"),
    WORK_WRITE: ("Create and modify work", "work"),
    APPROVAL_DECIDE: ("Decide approvals", "work"),
    INDUSTRIAL_READ: ("Read industrial data", "industrial"),
    INDUSTRIAL_WRITE: ("Write industrial data", "industrial"),
    AI_READ: ("Use agents, workflows and LLM providers", "ai"),
    AI_MANAGE: ("Configure agents, workflows and LLM providers", "ai"),
    ML_READ: ("Read ML models and predictions", "ml"),
    ML_MANAGE: ("Train, promote, roll back and retire ML models", "ml"),
    ML_OPERATE: ("Submit ML feedback and acknowledge findings", "ml"),
    COPILOT_READ: ("Read Copilot conversations and investigations", "copilot"),
    COPILOT_USE: ("Run investigations and prepare Copilot actions", "copilot"),
    COPILOT_KNOWLEDGE_MANAGE: ("Upload and remove Copilot knowledge sources", "copilot"),
    COPILOT_MANAGE: ("Manage all Copilot records in the organization", "copilot"),
    MEMORY_READ: ("Search and read organizational memory", "memory"),
    MEMORY_WRITE: ("Ingest and update organizational memory", "memory"),
    MEMORY_MANAGE: ("Delete, correct and administer organizational memory", "memory"),
    MEMORY_FEEDBACK: ("Confirm, correct or flag organizational memory", "memory"),
    PRODUCTION_READ: ("Read production monitoring, trends and reports", "production"),
    PRODUCTION_MANAGE: (
        "Manage production alerts, targets, downtime and reports",
        "production",
    ),
    OPERATIONS_MANAGE: ("Manage retention, alerts and operations", "operations"),
    AUDIT_READ: ("Read audit events", "operations"),
    ADMIN_ACCESS: ("Access administration", "administration"),
}

ALL_PERMISSIONS = frozenset(DEFAULT_PERMISSIONS)
TENANT_PERMISSIONS = ALL_PERMISSIONS - {ADMIN_ACCESS}

DEFAULT_ROLE_PERMISSIONS: dict[str, tuple[str, frozenset[str]]] = {
    "owner": ("Owner", ALL_PERMISSIONS),
    "admin": ("Administrator", TENANT_PERMISSIONS),
    "superadmin": ("Platform administrator", ALL_PERMISSIONS),
    "operator": (
        "Operator",
        frozenset(
            {
                ORGANIZATION_READ,
                CONNECTOR_READ,
                WORK_READ,
                WORK_WRITE,
                INDUSTRIAL_READ,
                INDUSTRIAL_WRITE,
                AI_READ,
                ML_READ,
                ML_OPERATE,
                COPILOT_READ,
                COPILOT_USE,
                MEMORY_READ,
                MEMORY_WRITE,
                MEMORY_FEEDBACK,
                PRODUCTION_READ,
                PRODUCTION_MANAGE,
            }
        ),
    ),
    "viewer": (
        "Viewer",
        frozenset(
            {
                ORGANIZATION_READ,
                WORK_READ,
                INDUSTRIAL_READ,
                CONNECTOR_READ,
                AI_READ,
                ML_READ,
                COPILOT_READ,
                MEMORY_READ,
                PRODUCTION_READ,
            }
        ),
    ),
    "approver": (
        "Approver",
        frozenset(
            {
                ORGANIZATION_READ,
                WORK_READ,
                APPROVAL_DECIDE,
                INDUSTRIAL_READ,
                AI_READ,
                ML_READ,
                COPILOT_READ,
                MEMORY_READ,
                MEMORY_FEEDBACK,
                PRODUCTION_READ,
            }
        ),
    ),
    "member": (
        "Member",
        frozenset(
            {
                ORGANIZATION_READ,
                WORK_READ,
                INDUSTRIAL_READ,
                CONNECTOR_READ,
                AI_READ,
                ML_READ,
                COPILOT_READ,
                MEMORY_READ,
                MEMORY_FEEDBACK,
                PRODUCTION_READ,
            }
        ),
    ),
}


async def ensure_permission_catalog(session: AsyncSession) -> None:
    repo = PermissionRepository(session)
    for code, (name, category) in DEFAULT_PERMISSIONS.items():
        if await repo.get_by_code(code) is None:
            # Concurrent first registrations can race the check; INSERT IGNORE
            # keeps the global catalogue idempotent without aborting the tenant.
            await session.execute(
                insert(Permission)
                .prefix_with("IGNORE")
                .values(code=code, name=name, category=category)
            )


async def ensure_default_roles(session: AsyncSession, *, organization_id: str) -> dict[str, Role]:
    await ensure_permission_catalog(session)
    roles = RoleRepository(session)
    permissions = PermissionRepository(session)
    created: dict[str, Role] = {}
    for slug, (name, codes) in DEFAULT_ROLE_PERMISSIONS.items():
        role = await roles.get_by_slug(organization_id=organization_id, slug=slug)
        if role is None:
            role = await roles.create(
                organization_id=organization_id,
                name=name,
                slug=slug,
                description=f"Default {name.lower()} role.",
                is_system=True,
            )
        current = await roles.list_permissions(role_id=role.id)
        existing = {item.code: item for item in current}
        for code in codes - set(existing):
            permission = await permissions.get_by_code(code)
            if permission is not None:
                await roles.add_permission(role_id=role.id, permission_id=permission.id)
        for code in set(existing) - codes:
            await roles.remove_permission(role_id=role.id, permission_id=existing[code].id)
        created[slug] = role
    return created
