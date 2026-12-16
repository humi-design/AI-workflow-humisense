"""Application factory.

``create_app`` is the only place where the object graph is assembled, which
keeps tests able to build an isolated app with their own settings.
"""

from __future__ import annotations

import hmac
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1.router import api_router
from app.connectors.bootstrap import build_connector_registry
from app.core.body_limit import RequestBodyLimitMiddleware
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.metrics import render_metrics
from app.core.middleware import RequestContextMiddleware, SecurityHeadersMiddleware
from app.database.session import Database
from app.services.system import SystemService

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    database = Database(
        settings.database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle_seconds=settings.db_pool_recycle_seconds,
        connect_timeout_seconds=settings.db_connect_timeout_seconds,
    )
    started_at = datetime.now(UTC)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "application_starting",
            extra={"event": "application_starting"},
        )
        try:
            await database.ping()
            logger.info(
                "database_connected",
                extra={"event": "database_connected"},
            )
        except Exception as exc:
            logger.error(
                "database_connection_failed",
                extra={"event": "database_connection_failed"},
                exc_info=exc,
            )
            if settings.db_require_on_startup:
                raise
        yield
        await database.dispose()
        logger.info("application_stopped", extra={"event": "application_stopped"})

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Industrial AI Operating System API",
        docs_url=settings.docs_url,
        redoc_url=None,
        openapi_url=settings.openapi_url,
        lifespan=lifespan,
    )

    app.state.settings = settings
    app.state.database = database
    app.state.started_at = started_at
    app.state.system_service = SystemService(
        database=database,
        settings=settings,
        started_at=started_at,
    )
    app.state.connector_registry = build_connector_registry()

    register_exception_handlers(app)

    # Added last = executed first. The request context and security headers must
    # wrap host validation so rejected requests still carry an id and headers.
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.allowed_hosts,
    )
    app.add_middleware(RequestBodyLimitMiddleware, max_bytes=settings.max_request_bytes)
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.is_production)
    app.add_middleware(
        RequestContextMiddleware,
        header_name=settings.request_id_header,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=settings.cors_allow_credentials,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept",
            "X-Request-ID",
            "X-CSRF-Token",
            "X-Step-Up-Token",
        ],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )

    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.get("/metrics", include_in_schema=False, response_class=PlainTextResponse)
    async def metrics_endpoint(
        authorization: str | None = Header(default=None),
    ) -> PlainTextResponse:
        if not settings.metrics_enabled:
            raise HTTPException(status_code=404)
        expected = settings.metrics_token.get_secret_value() if settings.metrics_token else None
        if expected:
            supplied = (authorization or "").removeprefix("Bearer ").strip()
            if not hmac.compare_digest(supplied, expected):
                raise HTTPException(status_code=401, detail="Metrics authentication failed.")
        elif settings.is_production:
            # Do not expose operational counters anonymously on a public host.
            raise HTTPException(status_code=404)
        return PlainTextResponse(render_metrics(), media_type="text/plain; version=0.0.4")

    @app.get("/", include_in_schema=False)
    async def service_root() -> dict[str, str | None]:
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "status": "ok",
            "health": f"{settings.api_v1_prefix}/health",
            "docs": settings.docs_url,
        }

    return app
