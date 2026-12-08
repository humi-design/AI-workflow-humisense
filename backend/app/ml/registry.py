"""Database-backed model registry and lifecycle management."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BadRequestError, NotFoundError
from app.ml.artifacts import ArtifactStore
from app.models.ml import MLModelEvaluation, MLModelReferenceDistribution
from app.models.platform import MLModel
from app.repositories.base import utcnow
from app.services.operations import AuditService

VALID_TRANSITIONS = {
    "trained": {"shadow", "active", "retired"},
    "shadow": {"active", "retired"},
    "active": {"retired"},
    "retired": set(),
}


def model_dict(model: MLModel) -> dict[str, Any]:
    return {
        "id": model.id,
        "name": model.name,
        "version": model.version,
        "status": model.status,
        "model_id": model.id,
        "tenant_id": model.organization_id,
        "model_name": model.name,
        "model_version": model.version,
        "model_type": model.model_type,
        "scope_type": model.scope_type,
        "machine_id": model.machine_id,
        "tag_id": model.tag_id,
        "production_line_id": model.production_line_id,
        "framework": model.framework,
        "feature_list": model.feature_names,
        "input_schema": model.input_schema_json,
        "output_schema": model.output_schema_json,
        "hyperparameters": model.parameters_json,
        "evaluation_metrics": model.metrics_json,
        "artifact_path": model.artifact_path,
        "artifact_checksum_sha256": model.artifact_checksum_sha256,
        "training_period_start": model.training_window_start,
        "training_period_end": model.training_window_end,
        "training_row_count": model.training_row_count,
        "last_trained_at": model.trained_at,
        "trained_by": model.trained_by_user_id,
        "data_is_synthetic": model.data_is_synthetic,
        "deployment_status": model.status,
        "description": model.description,
        "retired_at": model.retired_at,
        "created_at": model.created_at,
    }


class ModelRegistryService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.artifacts = ArtifactStore(settings)
        self.audit = AuditService(session)

    def _scope_conditions(self, model: MLModel) -> list[Any]:
        return [
            MLModel.organization_id == model.organization_id,
            MLModel.name == model.name,
            MLModel.scope_type == model.scope_type,
            MLModel.machine_id == model.machine_id,
            MLModel.tag_id == model.tag_id,
            MLModel.production_line_id == model.production_line_id,
        ]

    async def register(
        self,
        *,
        organization_id: str,
        name: str,
        model_type: str,
        version: str | None = None,
        scope_type: str = "tag",
        machine_id: str | None = None,
        tag_id: str | None = None,
        production_line_id: str | None = None,
        feature_names: list[str] | None = None,
        parameters: dict[str, Any] | None = None,
        metrics: dict[str, Any] | None = None,
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        training_start: datetime | None = None,
        training_end: datetime | None = None,
        row_count: int = 0,
        artifact_path: str | None = None,
        artifact_checksum: str | None = None,
        synthetic: bool = False,
        actor_user_id: str | None = None,
        training_job_id: str | None = None,
        description: str | None = None,
        reference_distribution: dict[str, Any] | None = None,
        status: str = "trained",
    ) -> MLModel:
        version = version or utcnow().strftime("%Y%m%d%H%M%S%f")
        existing = (
            await self.session.execute(
                select(MLModel.id).where(
                    MLModel.organization_id == organization_id,
                    MLModel.name == name,
                    MLModel.version == version,
                )
            )
        ).scalar_one_or_none()
        if existing:
            raise BadRequestError("This model version already exists.")
        model = MLModel(
            organization_id=organization_id,
            name=name,
            model_type=model_type,
            version=version,
            status=status,
            framework="numpy+pandas+scikit-learn",
            feature_names=feature_names or [],
            parameters_json=parameters or {},
            metrics_json=metrics or {},
            training_window_start=training_start,
            training_window_end=training_end,
            training_row_count=row_count,
            trained_at=utcnow(),
            created_by_user_id=actor_user_id,
            metadata_json={"layer": "06"},
            description=description,
            scope_type=scope_type,
            machine_id=machine_id,
            tag_id=tag_id,
            production_line_id=production_line_id,
            input_schema_json=input_schema or {},
            output_schema_json=output_schema or {},
            artifact_path=artifact_path,
            artifact_checksum_sha256=artifact_checksum,
            data_is_synthetic=synthetic,
            trained_by_user_id=actor_user_id,
            training_job_id=training_job_id,
            reference_distribution_json=reference_distribution or {},
        )
        self.session.add(model)
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="ml.model.registered",
            entity_type="ml_model",
            entity_id=model.id,
            actor_user_id=actor_user_id,
            after={"name": name, "version": version, "status": status},
            result="succeeded",
        )
        return model

    async def list_models(
        self, *, organization_id: str, name: str | None = None, limit: int = 100
    ) -> list[MLModel]:
        conditions = [MLModel.organization_id == organization_id]
        if name:
            conditions.append(MLModel.name == name)
        stmt = (
            select(MLModel)
            .where(*conditions)
            .order_by(MLModel.trained_at.desc(), MLModel.version.desc())
            .limit(min(max(limit, 1), 500))
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def versions(self, *, organization_id: str, name: str) -> list[MLModel]:
        stmt = (
            select(MLModel)
            .where(MLModel.organization_id == organization_id, MLModel.name == name)
            .order_by(MLModel.trained_at.desc(), MLModel.version.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_version(self, *, organization_id: str, name: str, version: str) -> MLModel:
        model = (
            await self.session.execute(
                select(MLModel).where(
                    MLModel.organization_id == organization_id,
                    MLModel.name == name,
                    MLModel.version == version,
                )
            )
        ).scalar_one_or_none()
        if model is None:
            raise NotFoundError("The model version was not found.")
        return model

    async def active_model(
        self,
        *,
        organization_id: str,
        name: str,
        machine_id: str | None = None,
        tag_id: str | None = None,
    ) -> MLModel | None:
        conditions = [
            MLModel.organization_id == organization_id,
            MLModel.name == name,
            MLModel.status == "active",
        ]
        if tag_id:
            conditions.extend([MLModel.tag_id == tag_id, MLModel.scope_type == "tag"])
        elif machine_id:
            conditions.extend([MLModel.machine_id == machine_id, MLModel.scope_type == "machine"])
        else:
            conditions.append(MLModel.scope_type == "global")
        return (
            await self.session.execute(
                select(MLModel)
                .where(*conditions)
                .order_by(MLModel.trained_at.desc(), MLModel.version.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def promote(
        self,
        *,
        organization_id: str,
        name: str,
        version: str,
        target_status: str,
        actor_user_id: str,
    ) -> MLModel:
        if target_status not in {"shadow", "active"}:
            raise BadRequestError("Promotion target must be shadow or active.")
        model = await self.get_version(organization_id=organization_id, name=name, version=version)
        if target_status not in VALID_TRANSITIONS.get(model.status, set()):
            raise BadRequestError(f"Cannot promote a model from {model.status} to {target_status}.")
        if target_status == "active":
            current = list(
                (
                    await self.session.execute(
                        select(MLModel).where(
                            *self._scope_conditions(model), MLModel.status == "active"
                        )
                    )
                )
                .scalars()
                .all()
            )
            for item in current:
                if item.id != model.id:
                    item.status = "retired"
                    item.retired_at = utcnow()
        model.status = target_status
        model.retired_at = None
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="ml.model.promoted",
            entity_type="ml_model",
            entity_id=model.id,
            actor_user_id=actor_user_id,
            after={"version": version, "status": target_status},
            result="succeeded",
        )
        return model

    async def rollback(
        self,
        *,
        organization_id: str,
        name: str,
        version: str,
        actor_user_id: str,
    ) -> MLModel:
        model = await self.get_version(organization_id=organization_id, name=name, version=version)
        if model.status not in {"trained", "shadow", "retired", "active"}:
            raise BadRequestError("This model version cannot be activated.")
        current = list(
            (
                await self.session.execute(
                    select(MLModel).where(
                        *self._scope_conditions(model), MLModel.status == "active"
                    )
                )
            )
            .scalars()
            .all()
        )
        for item in current:
            if item.id != model.id:
                item.status = "retired"
                item.retired_at = utcnow()
        model.status = "active"
        model.retired_at = None
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="ml.model.rollback",
            entity_type="ml_model",
            entity_id=model.id,
            actor_user_id=actor_user_id,
            after={"version": version, "status": "active"},
            result="succeeded",
        )
        return model

    async def retire(
        self, *, organization_id: str, name: str, version: str, actor_user_id: str
    ) -> MLModel:
        model = await self.get_version(organization_id=organization_id, name=name, version=version)
        model.status = "retired"
        model.retired_at = utcnow()
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="ml.model.retired",
            entity_type="ml_model",
            entity_id=model.id,
            actor_user_id=actor_user_id,
            after={"version": version},
            result="succeeded",
        )
        return model

    async def evaluate(
        self,
        *,
        organization_id: str,
        model: MLModel,
        evaluation_type: str,
        metrics: dict[str, Any],
        baseline_metrics: dict[str, Any] | None = None,
        dataset_start: datetime | None = None,
        dataset_end: datetime | None = None,
        row_count: int = 0,
        passed: bool = False,
        notes: str | None = None,
    ) -> MLModelEvaluation:
        evaluation = MLModelEvaluation(
            organization_id=organization_id,
            model_id=model.id,
            model_version=model.version,
            evaluation_type=evaluation_type,
            metrics_json=metrics,
            baseline_metrics_json=baseline_metrics or {},
            dataset_start=dataset_start,
            dataset_end=dataset_end,
            row_count=row_count,
            synthetic=model.data_is_synthetic,
            passed=passed,
            notes=notes,
        )
        self.session.add(evaluation)
        await self.session.flush()
        return evaluation

    async def store_reference(
        self,
        *,
        organization_id: str,
        model: MLModel,
        feature_name: str,
        distribution: dict[str, Any],
        window_start: datetime | None = None,
        window_end: datetime | None = None,
    ) -> MLModelReferenceDistribution:
        item = MLModelReferenceDistribution(
            organization_id=organization_id,
            model_id=model.id,
            model_version=model.version,
            feature_name=feature_name,
            window_start=window_start,
            window_end=window_end,
            sample_count=int(distribution.get("sample_count", 0)),
            distribution_json=distribution,
        )
        self.session.add(item)
        await self.session.flush()
        return item
