"""System-level service: liveness and dependency readiness."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime, timedelta

from app.core.config import Settings
from app.database.session import Database
from app.schemas.health import (
    ComponentHealth,
    HealthSummaryResponse,
    LivenessResponse,
    OperationalHealthResponse,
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

    async def operational(self) -> OperationalHealthResponse:
        checks: dict[str, ComponentHealth] = {"database": await self._check_database()}
        details: dict[str, str | int | float | bool | None] = {}
        try:
            from sqlalchemy import func, select

            from app.models.ingestion import ConnectorRun
            from app.models.integration import Connector
            from app.models.platform import LLMProviderConfig, MLModel, TaskRun

            async with self._database.session_factory()() as session:
                latest_run = (
                    await session.execute(
                        select(func.max(TaskRun.completed_at)).where(TaskRun.status == "succeeded")
                    )
                ).scalar_one()
                stale_after = self._now().replace(tzinfo=None) - timedelta(
                    minutes=self._settings.task_heartbeat_stale_minutes
                )
                jobs_ok = latest_run is not None and latest_run >= stale_after
                checks["scheduled_jobs"] = ComponentHealth(
                    status="ok" if jobs_ok else "unavailable",
                    detail=(
                        f"Last successful scheduled task: {latest_run.isoformat()}"
                        if latest_run
                        else "No successful scheduled task has run."
                    ),
                )
                details["last_successful_task"] = latest_run.isoformat() if latest_run else None
                failed_connectors = (
                    await session.execute(
                        select(func.count())
                        .select_from(ConnectorRun)
                        .where(
                            ConnectorRun.status == "failed",
                            ConnectorRun.started_at >= stale_after,
                        )
                    )
                ).scalar_one()
                checks["connectors"] = ComponentHealth(
                    status="ok" if failed_connectors == 0 else "unavailable",
                    detail=f"{failed_connectors} connector run(s) failed in the health window.",
                )
                enabled_providers = (
                    await session.execute(
                        select(func.count())
                        .select_from(LLMProviderConfig)
                        .where(LLMProviderConfig.enabled.is_(True))
                    )
                ).scalar_one()
                unhealthy_providers = (
                    await session.execute(
                        select(func.count())
                        .select_from(LLMProviderConfig)
                        .where(
                            LLMProviderConfig.enabled.is_(True),
                            LLMProviderConfig.last_health_status == "unhealthy",
                        )
                    )
                ).scalar_one()
                checks["llm_providers"] = ComponentHealth(
                    status="ok" if unhealthy_providers == 0 else "unavailable",
                    detail=(
                        f"{enabled_providers} enabled provider(s), {unhealthy_providers} unhealthy."
                    ),
                )
                details["enabled_llm_providers"] = int(enabled_providers)
                active_models = (
                    await session.execute(
                        select(func.count()).select_from(MLModel).where(MLModel.status == "active")
                    )
                ).scalar_one()
                details["active_ml_models"] = int(active_models)
                connector_total = (
                    await session.execute(select(func.count()).select_from(Connector))
                ).scalar_one()
                details["connectors_configured"] = int(connector_total)
        except Exception as exc:  # noqa: BLE001
            logger.warning("operational_health_failed", exc_info=exc)
            checks["operations"] = ComponentHealth(
                status="unavailable", detail="Operational checks could not be completed."
            )
        status = "ok" if all(item.status == "ok" for item in checks.values()) else "degraded"
        return OperationalHealthResponse(
            status=status,
            service=self._settings.app_name,
            version=self._settings.app_version,
            environment=self._settings.environment,
            timestamp=self._now(),
            uptime_seconds=self._uptime(),
            checks=checks,
            details=details,
        )
