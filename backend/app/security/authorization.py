"""Central route-to-permission mapping for backend authorization."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import DbSessionDep, SettingsDep, get_principal
from app.core.errors import ForbiddenError, UnauthorizedError
from app.services.permissions import (
    ADMIN_ACCESS,
    AI_MANAGE,
    AI_READ,
    APPROVAL_DECIDE,
    AUDIT_READ,
    CONNECTOR_CREDENTIALS,
    CONNECTOR_MANAGE,
    CONNECTOR_READ,
    COPILOT_KNOWLEDGE_MANAGE,
    COPILOT_READ,
    COPILOT_USE,
    INDUSTRIAL_READ,
    INDUSTRIAL_WRITE,
    MEMORY_FEEDBACK,
    MEMORY_MANAGE,
    MEMORY_READ,
    MEMORY_WRITE,
    ML_MANAGE,
    ML_OPERATE,
    ML_READ,
    ORGANIZATION_READ,
    PRODUCTION_MANAGE,
    PRODUCTION_READ,
    ROLE_MANAGE,
    USER_MANAGE,
    WORK_READ,
    WORK_WRITE,
)

_bearer = HTTPBearer(auto_error=False)


def required_permission(path: str, method: str) -> str | None:
    """Return the permission required for a route, or None for public routes."""
    method = method.upper()
    if path.startswith("/api/v1/auth") or path.startswith("/api/v1/health"):
        return None
    if path in {"/api/v1/meta", "/api/v1/connectors/catalog"}:
        return None
    if path.startswith("/api/v1/webhooks/"):
        return None
    if path.startswith("/api/v1/notifications"):
        return None
    if path.startswith("/api/v1/organizations"):
        return None  # Organization routes declare their own fine-grained dependencies.
    if path.startswith("/api/v1/platform"):
        return None  # Platform routes require the separate platform-admin boundary.
    if path.startswith("/api/v1/audit-events"):
        return AUDIT_READ
    if path.startswith("/api/v1/inbox"):
        return WORK_READ if method == "GET" else WORK_WRITE
    if path.startswith("/api/v1/approvals"):
        if "/decision" in path or path.endswith("/result"):
            return APPROVAL_DECIDE
        return WORK_READ if method == "GET" else WORK_WRITE
    if path == "/api/v1/production" or path.startswith("/api/v1/production/"):
        if method == "GET":
            return PRODUCTION_READ
        return PRODUCTION_MANAGE
    if path.startswith("/api/v1/mini"):
        return WORK_READ
    if path.startswith("/api/v1/memory"):
        if path.endswith("/feedback"):
            return MEMORY_FEEDBACK
        if method == "DELETE":
            return MEMORY_MANAGE
        if method == "GET":
            return MEMORY_READ
        return MEMORY_WRITE
    if path.startswith("/api/v1/companion"):
        return COPILOT_READ if method == "GET" else COPILOT_USE
    if path.startswith("/api/v1/copilot"):
        if method == "GET":
            return COPILOT_READ
        if path.endswith("/approve") or path.endswith("/reject"):
            return APPROVAL_DECIDE
        if path.startswith("/api/v1/copilot/knowledge"):
            return COPILOT_KNOWLEDGE_MANAGE
        if path.endswith("/execute") or path.startswith("/api/v1/copilot/actions"):
            return COPILOT_USE
        return COPILOT_USE
    if path.startswith("/api/v1/ml"):
        if path.endswith(("/assessment", "/method-recommendations")):
            return ML_READ
        if method == "GET":
            return ML_READ
        if path.endswith(("/feedback", "/acknowledge", "/resolve")):
            return ML_OPERATE
        if path.endswith(("/train", "/promote", "/rollback", "/retire")):
            return ML_MANAGE
        return ML_OPERATE
    if path.startswith("/api/v1/canary"):
        if method == "GET" or path.endswith(("/preview", "/latest")):
            return CONNECTOR_READ
        return CONNECTOR_MANAGE
    if path.startswith("/api/v1/connectors"):
        if "/catalog" in path:
            return None
        if path.endswith(("/test", "/connect", "/disconnect", "/webhook-secret")):
            return CONNECTOR_CREDENTIALS
        if path.endswith(("/csv", "/sync")) or "/quarantine/" in path:
            return CONNECTOR_MANAGE
        return CONNECTOR_READ if method == "GET" else CONNECTOR_MANAGE
    if path.startswith("/api/v1/permissions"):
        return ADMIN_ACCESS if method == "POST" else ROLE_MANAGE
    if path.startswith("/api/v1/roles"):
        return ROLE_MANAGE
    if path.startswith("/api/v1/users/") and "/roles" in path:
        return ROLE_MANAGE
    if path.startswith("/api/v1/departments") or path.startswith("/api/v1/employees"):
        return ORGANIZATION_READ if method == "GET" else USER_MANAGE
    if path.startswith("/api/v1/connected-accounts"):
        return CONNECTOR_READ if method == "GET" else CONNECTOR_MANAGE
    if path.startswith("/api/v1/source-events"):
        return WORK_READ if method == "GET" else WORK_WRITE
    if path.startswith("/api/v1/workforce"):
        if "/approvals" in path:
            return AI_READ if method == "GET" else APPROVAL_DECIDE
        if path.startswith("/api/v1/workforce/agents") and method != "GET":
            return AI_MANAGE
        return AI_READ
    industrial_prefixes = (
        "/api/v1/production-lines",
        "/api/v1/machines",
        "/api/v1/industrial-tags",
        "/api/v1/sensor-readings",
        "/api/v1/anomalies",
        "/api/v1/recommendations",
    )
    if path.startswith(industrial_prefixes):
        return INDUSTRIAL_READ if method == "GET" else INDUSTRIAL_WRITE
    work_prefixes = (
        "/api/v1/work-items",
        "/api/v1/tasks",
        "/api/v1/ai-executions",
        "/api/v1/conversations",
        "/api/v1/messages",
        "/api/v1/documents",
        "/api/v1/knowledge-records",
    )
    if path.startswith(work_prefixes):
        return WORK_READ if method == "GET" else WORK_WRITE
    # Fail closed for future routes that have not declared a permission.
    return ADMIN_ACCESS


async def authorize_request(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    settings: SettingsDep,
    session: DbSessionDep,
) -> None:
    permission = required_permission(request.url.path, request.method)
    if permission is None:
        return
    if credentials is None:
        raise UnauthorizedError("A bearer access token is required.")
    principal = await get_principal(request, credentials, settings, session)
    if not principal.has_permission(permission):
        raise ForbiddenError("You do not have permission for this action.")
