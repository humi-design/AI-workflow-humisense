"""Aggregate v1 router."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1.endpoints import (
    ai,
    auth,
    canary,
    collaboration,
    companion,
    connectors,
    copilot,
    health,
    identity,
    inbox,
    industrial,
    integrations,
    memory,
    meta,
    mini,
    ml,
    ml_intelligence,
    operations,
    operations_platform,
    organizations,
    people,
    platform,
    production,
    webhooks,
    work,
    workforce,
)
from app.security.authorization import authorize_request

api_router = APIRouter(dependencies=[Depends(authorize_request)])
api_router.include_router(health.router)
api_router.include_router(meta.router)
api_router.include_router(auth.router)
api_router.include_router(organizations.router)
api_router.include_router(inbox.router)
api_router.include_router(mini.router)
api_router.include_router(work.router)
api_router.include_router(workforce.router)
api_router.include_router(people.router)
api_router.include_router(identity.router)
api_router.include_router(connectors.router)
api_router.include_router(canary.router)
api_router.include_router(webhooks.router)
api_router.include_router(integrations.router)
api_router.include_router(industrial.router)
api_router.include_router(collaboration.router)
api_router.include_router(companion.router)
api_router.include_router(memory.router)
api_router.include_router(production.router)
api_router.include_router(copilot.router)
api_router.include_router(operations.router)
api_router.include_router(operations_platform.router)
api_router.include_router(ai.router)
api_router.include_router(ml.router)
api_router.include_router(ml_intelligence.router)
api_router.include_router(platform.router)
