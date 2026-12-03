"""Service metadata endpoint (non-sensitive)."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import SettingsDep

router = APIRouter(tags=["meta"])

MODULES = [
    "api",
    "core",
    "database",
    "models",
    "schemas",
    "repositories",
    "services",
    "security",
    "connectors",
    "intelligence",
    "llm",
    "ml",
    "agents",
    "workflows",
    "memory",
    "tasks",
    "identity",
    "people",
    "industrial",
    "collaboration",
    "operations",
]


class MetaResponse(BaseModel):
    name: str
    version: str
    environment: str
    api_prefix: str
    modules: list[str]


@router.get("/meta", response_model=MetaResponse, summary="Service metadata")
async def meta(settings: SettingsDep) -> MetaResponse:
    return MetaResponse(
        name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        api_prefix=settings.api_v1_prefix,
        modules=MODULES,
    )
