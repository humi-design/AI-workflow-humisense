"""System-level service: liveness and dependency readiness."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime

from app.core.config import Settings
from app.database.session import Database
from app.schemas.health import (
    ComponentHealth,
    HealthSummaryResponse,
    LivenessResponse,
    ReadinessResponse,
)

logger = logging.getLogger(__name__)


class SystemService:
    def __init__(self, *, database: Database, settings: Settings, started_at: datetime) -> None:
        self._database = database
        self._settings = settings
        self._started_at = started_at

    def _now(self) -> datetime:
        return datetime.now(UTC)

    def _uptime(self) -> float:
        return round((self._now() - self._started_at).total_seconds(), 3)

    def liveness(self) -> LivenessResponse:
        return LivenessResponse(
            service=self._settings.app_name,
            version=self._settings.app_version,
            environment=self._settings.environment,
            timestamp=self._now(),
            uptime_seconds=self._uptime(),
        )

    async def _check_database(self) -> ComponentHealth:
        started = time.perf_counter()
        try:
            await asyncio.wait_for(
                self._database.ping(), timeout=self._settings.health_db_timeout_seconds
            )
        except TimeoutError:
            logger.warning("database_readiness_timeout")
            return ComponentHealth(status="unavailable", detail="Database check timed out.")
        except Exception as exc:  # driver errors vary by deployment
            logger.warning("database_readiness_failed", exc_info=exc)
            return ComponentHealth(status="unavailable", detail="Database is unreachable.")
        return ComponentHealth(
            status="ok",
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
        )

    async def readiness(self) -> ReadinessResponse:
        checks = {"database": await self._check_database()}
        status = "ok" if all(item.status == "ok" for item in checks.values()) else "degraded"
        return ReadinessResponse(
            status=status,
            service=self._settings.app_name,
            version=self._settings.app_version,
            environment=self._settings.environment,
            timestamp=self._now(),
            checks=checks,
        )

    async def summary(self) -> HealthSummaryResponse:
        readiness = await self.readiness()
        return HealthSummaryResponse(
            **readiness.model_dump(),
            uptime_seconds=self._uptime(),
        )
