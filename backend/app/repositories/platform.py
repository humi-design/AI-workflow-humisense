"""Repositories for Layer 06 platform records."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import case, func, select

from app.models.platform import (
    AgentDefinition,
    AgentRun,
    AgentRunStep,
    AlertEvent,
    AlertRule,
    LLMProviderConfig,
    LLMRoutingPolicy,
    LLMUsageEvent,
    MLModel,
    MLPrediction,
    RetentionPolicy,
    RetentionRun,
    WorkflowDefinition,
    WorkflowRun,
    WorkflowStepRun,
)
from app.repositories.base import BaseRepository


class LLMProviderConfigRepository(BaseRepository[LLMProviderConfig]):
    model = LLMProviderConfig

    async def get_by_provider(
        self, *, organization_id: str, provider: str
    ) -> LLMProviderConfig | None:
        stmt = select(LLMProviderConfig).where(
            *self._scoped_where(organization_id), LLMProviderConfig.provider == provider
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_enabled(self, *, organization_id: str) -> list[LLMProviderConfig]:
        stmt = (
            select(LLMProviderConfig)
            .where(*self._scoped_where(organization_id), LLMProviderConfig.enabled.is_(True))
            .order_by(LLMProviderConfig.is_default.desc(), LLMProviderConfig.created_at)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def clear_defaults(self, *, organization_id: str, except_id: str | None = None) -> None:
        for item in await self.list_enabled(organization_id=organization_id):
            if item.is_default and item.id != except_id:
                item.is_default = False
        await self._session.flush()


class LLMRoutingPolicyRepository(BaseRepository[LLMRoutingPolicy]):
    model = LLMRoutingPolicy

    async def get_by_operation(
        self, *, organization_id: str, operation_type: str
    ) -> LLMRoutingPolicy | None:
        stmt = select(LLMRoutingPolicy).where(
            *self._scoped_where(organization_id),
            LLMRoutingPolicy.operation_type == operation_type,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()


class LLMUsageRepository(BaseRepository[LLMUsageEvent]):
    model = LLMUsageEvent

    async def tokens_since(
        self, *, organization_id: str, since: datetime, provider: str | None = None
    ) -> int:
        stmt = select(func.coalesce(func.sum(LLMUsageEvent.total_tokens), 0)).where(
            LLMUsageEvent.organization_id == organization_id,
            LLMUsageEvent.created_at >= since,
        )
        if provider:
            stmt = stmt.where(LLMUsageEvent.provider == provider)
        return int((await self._session.execute(stmt)).scalar_one())

    async def summary(self, *, organization_id: str, since: datetime) -> list[dict[str, Any]]:
        stmt = (
            select(
                LLMUsageEvent.provider,
                LLMUsageEvent.model,
                func.count().label("requests"),
                func.coalesce(func.sum(LLMUsageEvent.prompt_tokens), 0).label("prompt_tokens"),
                func.coalesce(func.sum(LLMUsageEvent.completion_tokens), 0).label(
                    "completion_tokens"
                ),
                func.coalesce(func.sum(LLMUsageEvent.total_tokens), 0).label("total_tokens"),
                func.coalesce(func.sum(LLMUsageEvent.cost_micros), 0).label("cost_micros"),
                func.coalesce(func.avg(LLMUsageEvent.duration_ms), 0).label("avg_duration_ms"),
                func.coalesce(
                    func.sum(
                        case(
                            (LLMUsageEvent.status == "succeeded", 1),
                            else_=0,
                        )
                    ),
                    0,
                ).label("succeeded"),
                func.coalesce(
                    func.sum(
                        case(
                            (LLMUsageEvent.status != "succeeded", 1),
                            else_=0,
                        )
                    ),
                    0,
                ).label("failed"),
            )
            .where(
                LLMUsageEvent.organization_id == organization_id,
                LLMUsageEvent.created_at >= since,
            )
            .group_by(LLMUsageEvent.provider, LLMUsageEvent.model)
        )
        return [dict(row._mapping) for row in (await self._session.execute(stmt)).all()]

    async def list_events(
        self, *, organization_id: str, since: datetime, limit: int = 100
    ) -> list[LLMUsageEvent]:
        stmt = (
            select(LLMUsageEvent)
            .where(
                LLMUsageEvent.organization_id == organization_id,
                LLMUsageEvent.created_at >= since,
            )
            .order_by(LLMUsageEvent.created_at.desc())
            .limit(min(max(limit, 1), 500))
        )
        return list((await self._session.execute(stmt)).scalars().all())


class MLModelRepository(BaseRepository[MLModel]):
    model = MLModel

    async def latest(
        self, *, organization_id: str, name: str, model_type: str | None = None
    ) -> MLModel | None:
        stmt = select(MLModel).where(*self._scoped_where(organization_id), MLModel.name == name)
        if model_type:
            stmt = stmt.where(MLModel.model_type == model_type)
        stmt = stmt.order_by(MLModel.trained_at.desc(), MLModel.created_at.desc()).limit(1)
        return (await self._session.execute(stmt)).scalar_one_or_none()


class MLPredictionRepository(BaseRepository[MLPrediction]):
    model = MLPrediction

    async def list_for_model(
        self, *, organization_id: str, model_id: str, limit: int = 100
    ) -> list[MLPrediction]:
        stmt = (
            select(MLPrediction)
            .where(
                *self._scoped_where(organization_id),
                MLPrediction.model_id == model_id,
            )
            .order_by(MLPrediction.created_at.desc())
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class AgentDefinitionRepository(BaseRepository[AgentDefinition]):
    model = AgentDefinition

    async def get_by_key(self, *, organization_id: str, key: str) -> AgentDefinition | None:
        stmt = select(AgentDefinition).where(
            *self._scoped_where(organization_id), AgentDefinition.key == key
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()


class AgentRunRepository(BaseRepository[AgentRun]):
    model = AgentRun

    async def get_by_idempotency(
        self, *, organization_id: str, idempotency_key: str
    ) -> AgentRun | None:
        stmt = select(AgentRun).where(
            *self._scoped_where(organization_id),
            AgentRun.idempotency_key == idempotency_key,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_filtered(
        self,
        *,
        organization_id: str,
        status: str | None = None,
        agent_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AgentRun]:
        conditions = self._scoped_where(organization_id)
        if status:
            conditions.append(AgentRun.status == status)
        if agent_id:
            conditions.append(AgentRun.agent_id == agent_id)
        stmt = (
            select(AgentRun)
            .where(*conditions)
            .order_by(AgentRun.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class AgentRunStepRepository(BaseRepository[AgentRunStep]):
    model = AgentRunStep

    async def list_for_run(self, *, organization_id: str, run_id: str) -> list[AgentRunStep]:
        stmt = (
            select(AgentRunStep)
            .where(*self._scoped_where(organization_id), AgentRunStep.run_id == run_id)
            .order_by(AgentRunStep.step_number)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class WorkflowDefinitionRepository(BaseRepository[WorkflowDefinition]):
    model = WorkflowDefinition

    async def get_by_key(self, *, organization_id: str, key: str) -> WorkflowDefinition | None:
        stmt = (
            select(WorkflowDefinition)
            .where(*self._scoped_where(organization_id), WorkflowDefinition.key == key)
            .order_by(WorkflowDefinition.version.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()


class WorkflowRunRepository(BaseRepository[WorkflowRun]):
    model = WorkflowRun


class WorkflowStepRunRepository(BaseRepository[WorkflowStepRun]):
    model = WorkflowStepRun

    async def list_for_run(self, *, organization_id: str, run_id: str) -> list[WorkflowStepRun]:
        stmt = (
            select(WorkflowStepRun)
            .where(*self._scoped_where(organization_id), WorkflowStepRun.run_id == run_id)
            .order_by(WorkflowStepRun.created_at)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class RetentionPolicyRepository(BaseRepository[RetentionPolicy]):
    model = RetentionPolicy

    async def get_by_class(
        self, *, organization_id: str, data_class: str
    ) -> RetentionPolicy | None:
        stmt = select(RetentionPolicy).where(
            *self._scoped_where(organization_id), RetentionPolicy.data_class == data_class
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()


class RetentionRunRepository(BaseRepository[RetentionRun]):
    model = RetentionRun


class AlertRuleRepository(BaseRepository[AlertRule]):
    model = AlertRule

    async def get_by_key(self, *, organization_id: str, key: str) -> AlertRule | None:
        stmt = select(AlertRule).where(*self._scoped_where(organization_id), AlertRule.key == key)
        return (await self._session.execute(stmt)).scalar_one_or_none()


class AlertEventRepository(BaseRepository[AlertEvent]):
    model = AlertEvent
