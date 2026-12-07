"""Background training jobs for Layer 06 models."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BadRequestError
from app.ml.adapter import IndustrialDataAdapter
from app.ml.anomaly import ewma_scores, fit_isolation_forest, robust_zscore
from app.ml.assessment import assess_series
from app.ml.drift import reference_distribution
from app.ml.forecasting import backtest
from app.ml.registry import ModelRegistryService
from app.models.ml import MLTrainingJob
from app.repositories.base import utcnow


class TrainingService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.adapter = IndustrialDataAdapter(session, settings)
        self.registry = ModelRegistryService(session, settings)

    async def create_job(
        self,
        *,
        organization_id: str,
        model_name: str,
        model_type: str,
        config: dict[str, Any],
        requested_by_user_id: str | None,
    ) -> MLTrainingJob:
        job = MLTrainingJob(
            organization_id=organization_id,
            model_name=model_name,
            model_type=model_type,
            status="queued",
            requested_by_user_id=requested_by_user_id,
            config_json=config,
            result_json={},
        )
        self.session.add(job)
        await self.session.flush()
        await self.session.refresh(job)
        return job

    async def run_queued(self, *, limit: int = 5) -> int:
        jobs = list(
            (
                await self.session.execute(
                    select(MLTrainingJob)
                    .where(MLTrainingJob.status == "queued")
                    .order_by(MLTrainingJob.created_at)
                    .limit(max(1, min(limit, 20)))
                )
            )
            .scalars()
            .all()
        )
        completed = 0
        for job in jobs:
            try:
                await self.execute(job)
                completed += 1
            except Exception as exc:  # noqa: BLE001 - job boundary
                job.status = "failed"
                job.error_category = "training_error"
                job.error_message = str(exc)[:500]
                job.completed_at = utcnow()
                await self.session.flush()
        return completed

    async def execute(self, job: MLTrainingJob) -> MLTrainingJob:
        job.status = "running"
        job.started_at = utcnow()
        job.progress = 5
        await self.session.flush()
        config = job.config_json or {}
        machine_id = config.get("machine_id")
        tag_id = config.get("tag_id")
        window_days = int(config.get("window_days") or 7)
        end = utcnow()
        start = end - timedelta(days=min(max(window_days, 1), self.settings.ml_max_window_days))
        try:
            if job.model_type in {"downtime_classifier", "quality_classifier"}:
                result = await self._train_classifier(job, config)
            elif job.model_type in {"seasonal_naive", "holt_winters", "production_forecast"}:
                result = await self._train_forecast(job, machine_id, tag_id, start, end)
            else:
                result = await self._train_anomaly(job, machine_id, tag_id, start, end, config)
            job.result_json = result
            job.progress = 100
            if result.get("status") == "not_trained":
                job.status = "completed"
                job.error_category = "not_trained"
                job.error_message = result.get("reason")
            else:
                job.status = "completed"
            job.completed_at = utcnow()
            await self.session.flush()
            return job
        except Exception as exc:
            job.status = "failed"
            job.error_category = "training_error"
            job.error_message = str(exc)[:500]
            job.completed_at = utcnow()
            await self.session.flush()
            raise

    async def _train_anomaly(
        self,
        job: MLTrainingJob,
        machine_id: str | None,
        tag_id: str | None,
        start: datetime,
        end: datetime,
        config: dict[str, Any],
    ) -> dict[str, Any]:
        series_list = await self.adapter.load_series(
            organization_id=job.organization_id,
            machine_id=machine_id,
            tag_id=tag_id,
            start=start,
            end=end,
        )
        if not series_list:
            return {
                "status": "not_trained",
                "reason": "No numeric readings were available for the requested scope.",
            }
        series = series_list[0]
        assessment = assess_series(
            series, method=job.model_type, min_points=self.settings.ml_min_anomaly_points
        )
        if assessment.status.value != "suitable":
            return {
                "status": "not_trained",
                "reason": " ".join(assessment.reasons),
                "assessment": assessment.as_dict(),
            }
        reference = reference_distribution(series.values)
        if job.model_type == "isolation_forest":
            fit = fit_isolation_forest(
                series,
                n_estimators=self.settings.ml_isolation_forest_estimators,
                min_points=max(200, self.settings.ml_min_anomaly_points),
            )
            if fit.get("status") != "ok":
                return {
                    "status": "not_trained",
                    "reason": fit.get("reason"),
                    "assessment": assessment.as_dict(),
                }
            version = utcnow().strftime("%Y%m%d%H%M%S%f")
            artifact = self.registry.artifacts.save_bytes(
                organization_id=job.organization_id,
                model_name=job.model_name,
                version=version,
                data=fit["artifact_bytes"],
            )
            model = await self.registry.register(
                organization_id=job.organization_id,
                name=job.model_name,
                model_type=job.model_type,
                version=version,
                scope_type="tag" if series.tag_id else "machine",
                machine_id=series.machine_id,
                tag_id=series.tag_id,
                feature_names=fit.get("features", []),
                parameters={
                    "contamination": fit.get("contamination"),
                    "n_estimators": self.settings.ml_isolation_forest_estimators,
                },
                metrics={
                    "anomaly_rate": float(
                        sum(fit.get("is_anomaly", [])) / max(1, len(fit.get("scores", [])))
                    )
                },
                input_schema={"features": fit.get("features", []), "unit": series.unit},
                output_schema={"score": "float", "is_anomaly": "bool"},
                training_start=series.timestamps[0],
                training_end=series.timestamps[-1],
                row_count=fit.get("observation_count", len(series.points)),
                artifact_path=artifact.path,
                artifact_checksum=artifact.checksum_sha256,
                synthetic=series.synthetic,
                actor_user_id=job.requested_by_user_id,
                training_job_id=job.id,
                description=f"Isolation Forest trained on {series.sensor_name}.",
                reference_distribution=reference,
            )
            await self.registry.store_reference(
                organization_id=job.organization_id,
                model=model,
                feature_name="value",
                distribution=reference,
                window_start=series.timestamps[0],
                window_end=series.timestamps[-1],
            )
            await self.registry.evaluate(
                organization_id=job.organization_id,
                model=model,
                evaluation_type="anomaly_detection",
                metrics={"anomaly_rate": model.metrics_json.get("anomaly_rate")},
                dataset_start=series.timestamps[0],
                dataset_end=series.timestamps[-1],
                row_count=model.training_row_count,
                passed=True,
                notes="Unlabelled anomaly model; recall requires ground-truth labels.",
            )
            return {"status": "trained", "model_id": model.id, "version": model.version}
        method = (
            ewma_scores(series.values) if job.model_type == "ewma" else robust_zscore(series.values)
        )
        model = await self.registry.register(
            organization_id=job.organization_id,
            name=job.model_name,
            model_type=job.model_type,
            scope_type="tag" if series.tag_id else "machine",
            machine_id=series.machine_id,
            tag_id=series.tag_id,
            feature_names=["value"],
            parameters={
                "baseline_median": method.get("baseline_median"),
                "baseline_mad": method.get("baseline_mad"),
                "threshold": method.get("threshold"),
            },
            metrics={
                "anomaly_rate": float(method.get("anomaly_count", 0) / max(1, len(series.points)))
            },
            input_schema={"features": ["value"], "unit": series.unit},
            output_schema={"score": "float", "is_anomaly": "bool"},
            training_start=series.timestamps[0],
            training_end=series.timestamps[-1],
            row_count=len(series.points),
            synthetic=series.synthetic,
            actor_user_id=job.requested_by_user_id,
            training_job_id=job.id,
            description=f"{job.model_type} baseline trained on {series.sensor_name}.",
            reference_distribution=reference,
        )
        await self.registry.store_reference(
            organization_id=job.organization_id,
            model=model,
            feature_name="value",
            distribution=reference,
            window_start=series.timestamps[0],
            window_end=series.timestamps[-1],
        )
        await self.registry.evaluate(
            organization_id=job.organization_id,
            model=model,
            evaluation_type="anomaly_detection",
            metrics=model.metrics_json,
            dataset_start=series.timestamps[0],
            dataset_end=series.timestamps[-1],
            row_count=len(series.points),
            passed=True,
            notes="Unlabelled statistical baseline.",
        )
        return {"status": "trained", "model_id": model.id, "version": model.version}

    async def _train_forecast(
        self,
        job: MLTrainingJob,
        machine_id: str | None,
        tag_id: str | None,
        start: datetime,
        end: datetime,
    ) -> dict[str, Any]:
        series_list = await self.adapter.load_series(
            organization_id=job.organization_id,
            machine_id=machine_id,
            tag_id=tag_id,
            start=start,
            end=end,
        )
        if not series_list:
            return {"status": "not_trained", "reason": "No numeric readings were available."}
        series = series_list[0]
        assessment = assess_series(
            series, method="forecast", min_points=self.settings.ml_min_forecast_points
        )
        if assessment.status.value != "suitable":
            return {
                "status": "not_trained",
                "reason": " ".join(assessment.reasons),
                "assessment": assessment.as_dict(),
            }
        evaluation = backtest(
            series.values,
            horizon=min(self.settings.ml_forecast_horizon, max(1, len(series.values) // 3)),
            method=job.model_type,
        )
        if evaluation.get("status") != "ok":
            return {"status": "not_trained", "reason": evaluation.get("reason")}
        model = await self.registry.register(
            organization_id=job.organization_id,
            name=job.model_name,
            model_type=job.model_type,
            scope_type="tag" if series.tag_id else "machine",
            machine_id=series.machine_id,
            tag_id=series.tag_id,
            feature_names=["value"],
            parameters={"season_length": 24},
            metrics=evaluation.get("metrics", {}),
            input_schema={"features": ["value"], "unit": series.unit},
            output_schema={"forecast": "list[float]"},
            training_start=series.timestamps[0],
            training_end=series.timestamps[-1],
            row_count=len(series.points),
            synthetic=series.synthetic,
            actor_user_id=job.requested_by_user_id,
            training_job_id=job.id,
            description=f"{job.model_type} forecast baseline for {series.sensor_name}.",
            reference_distribution=reference_distribution(series.values),
        )
        await self.registry.store_reference(
            organization_id=job.organization_id,
            model=model,
            feature_name="value",
            distribution=reference_distribution(series.values),
            window_start=series.timestamps[0],
            window_end=series.timestamps[-1],
        )
        await self.registry.evaluate(
            organization_id=job.organization_id,
            model=model,
            evaluation_type="forecasting",
            metrics=evaluation.get("metrics", {}),
            baseline_metrics=evaluation.get("baseline_metrics", {}),
            dataset_start=series.timestamps[0],
            dataset_end=series.timestamps[-1],
            row_count=len(series.points),
            passed=bool(evaluation.get("accepted")),
            notes="Chronological backtest against seasonal-naive.",
        )
        return {
            "status": "trained",
            "model_id": model.id,
            "version": model.version,
            "accepted": evaluation.get("accepted"),
        }

    async def _train_classifier(self, job: MLTrainingJob, config: dict[str, Any]) -> dict[str, Any]:
        labelled_rows = int(config.get("labelled_rows") or 0)
        positive = int(config.get("positive_labels") or 0)
        negative = int(config.get("negative_labels") or 0)
        if (
            labelled_rows < self.settings.ml_min_classification_rows
            or positive < 20
            or negative < 20
        ):
            return {
                "status": "not_trained",
                "reason": (
                    "The available labelled dataset does not meet the minimum "
                    "training requirements: "
                    "200 labelled rows, 20 positive and 20 negative examples."
                ),
                "prediction": None,
                "probability": None,
            }
        return {
            "status": "not_trained",
            "reason": (
                "Classifier training is gated behind the verified label pipeline and chronological "
                "validation. No classifier is registered in this release."
            ),
            "prediction": None,
            "probability": None,
        }

    async def train_now(
        self,
        *,
        organization_id: str,
        model_name: str,
        model_type: str,
        machine_id: str | None,
        tag_id: str | None,
        window_days: int,
        requested_by_user_id: str | None,
    ) -> MLTrainingJob:
        if not model_name.strip():
            raise BadRequestError("A model name is required.")
        job = await self.create_job(
            organization_id=organization_id,
            model_name=model_name.strip(),
            model_type=model_type,
            config={
                "machine_id": machine_id,
                "tag_id": tag_id,
                "window_days": window_days,
            },
            requested_by_user_id=requested_by_user_id,
        )
        return job
