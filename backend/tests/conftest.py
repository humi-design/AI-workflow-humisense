"""Shared test fixtures.

Tests run against a real MySQL 8 database (never SQLite) so migrations,
drivers and charset behaviour match production. The default URL points at the
local development container; override it with TEST_DATABASE_URL.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator

import pytest
import pytest_asyncio
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import OperationalError

import app.models  # noqa: F401 - register every table before cleanup
from alembic import command
from app.application import create_app
from app.core.config import BACKEND_ROOT, Settings
from app.database.base import Base
from app.database.session import Database

TEST_SECRET_KEY = "test-secret-key-not-used-in-production-0123456789"
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "mysql+aiomysql://humisense:humisense_dev_pw@127.0.0.1:3306/humisense_test?charset=utf8mb4",
)


def _sync_url(url: str) -> str:
    return make_url(url).set(drivername="mysql+pymysql").render_as_string(hide_password=False)


def _ensure_test_database(url: str) -> None:
    parsed = make_url(url)
    if not parsed.database:
        raise RuntimeError("TEST_DATABASE_URL must include a database name")
    server_engine = create_engine(parsed.set(drivername="mysql+pymysql").set(database=None))
    try:
        with server_engine.connect() as connection:
            connection.execute(
                text(
                    f"CREATE DATABASE IF NOT EXISTS `{parsed.database}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
                )
            )
            connection.commit()
    except OperationalError as exc:
        # Without CREATE privilege the database must already exist.
        if "denied" not in str(exc).lower():
            raise
        verify_engine = create_engine(_sync_url(url))
        try:
            with verify_engine.connect():
                pass
        except Exception as verify_exc:  # pragma: no cover - environment issue
            raise RuntimeError(
                f"Test database {parsed.database!r} is missing and cannot be created. "
                "Create it and grant privileges, or set TEST_DATABASE_URL."
            ) from verify_exc
        finally:
            verify_engine.dispose()
    finally:
        server_engine.dispose()


def build_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "secret_key": TEST_SECRET_KEY,
        "database_url": TEST_DATABASE_URL,
        "environment": "test",
        "debug": False,
        "cors_origins": ["http://localhost:5173"],
        "allowed_hosts": ["testserver", "localhost", "127.0.0.1"],
        "log_level": "WARNING",
        "log_format": "console",
        "enable_docs": True,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@pytest.fixture(scope="session")
def test_database_url() -> str:
    return TEST_DATABASE_URL


@pytest.fixture(scope="session", autouse=True)
def migrated_database(test_database_url: str) -> Iterator[None]:
    _ensure_test_database(test_database_url)
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", test_database_url)
    command.upgrade(config, "head")
    yield


@pytest.fixture(scope="session")
def alembic_config(test_database_url: str) -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", test_database_url)
    return config


@pytest.fixture(scope="session")
def sync_engine(test_database_url: str) -> Iterator[Engine]:
    engine = create_engine(_sync_url(test_database_url), pool_pre_ping=True)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_database(sync_engine: Engine, migrated_database: None) -> Iterator[None]:
    table_names = [
        table.name
        for table in reversed(Base.metadata.sorted_tables)
        if table.name != "alembic_version"
    ]
    with sync_engine.begin() as connection:
        for table_name in table_names:
            connection.execute(text(f"DELETE FROM `{table_name}`"))
    yield


@pytest.fixture
def settings() -> Settings:
    return build_settings()


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest_asyncio.fixture
async def database(settings: Settings) -> AsyncIterator[Database]:
    db = Database(settings.database_url, pool_size=2, max_overflow=0)
    yield db
    await db.dispose()


@pytest_asyncio.fixture
async def db_session(database: Database) -> AsyncIterator[object]:
    async with database.session_factory()() as session:
        yield session
        await session.rollback()
