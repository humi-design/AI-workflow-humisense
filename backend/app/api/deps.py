"""Shared FastAPI dependencies.

Dependencies only read from ``request.app.state``. No identity or tenant is
ever taken from client-supplied headers.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.database.session import Database
from app.services.system import SystemService


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_database(request: Request) -> Database:
    return request.app.state.database


def get_system_service(request: Request) -> SystemService:
    return request.app.state.system_service


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    database: Database = request.app.state.database
    async for session in database.session():
        yield session


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
DatabaseDep = Annotated[Database, Depends(get_database)]
SystemServiceDep = Annotated[SystemService, Depends(get_system_service)]
DbSessionDep = Annotated[AsyncSession, Depends(get_db_session)]
