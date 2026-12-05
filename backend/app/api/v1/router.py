"""Aggregate v1 router."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1.endpoints import (
    auth,
    collaboration,
    connectors,
    health,
    identity,
    industrial,
    integrations,
    meta,
    operations,
    organizations,
    people,
    platform,
    webhooks,
    work,
)
from app.security.authorization import authorize_request

api_router = APIRouter(dependencies=[Depends(authorize_request)])
api_router.include_router(health.router)
api_router.include_router(meta.router)
api_router.include_router(auth.router)
api_router.include_router(organizations.router)
api_router.include_router(work.router)
api_router.include_router(people.router)
api_router.include_router(identity.router)
api_router.include_router(connectors.router)
api_router.include_router(webhooks.router)
api_router.include_router(integrations.router)
api_router.include_router(industrial.router)
api_router.include_router(collaboration.router)
api_router.include_router(operations.router)
api_router.include_router(platform.router)
