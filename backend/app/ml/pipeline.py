"""Deterministic industrial ML pipeline.

Numerical anomaly detection is performed with statistics and scikit-learn
regression, never with an LLM. Every prediction carries model identity,
version, input window, source and validation status. A statistical anomaly is
not a confirmed machine failure.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError, NotFoundError
from app.models.industrial import IndustrialTag, SensorReading
from app.models.platform import MLModel, MLPrediction
from app.repositories.platform import MLModelRepository, MLPredictionRepository


@dataclass(slots=True)
class TrainingResult:
    model: MLModel
    metrics: dict[str, float]
    row_count: int


def _frame(rows: list[SensorReading]) -> pd.DataFrame:
    frame = pd.DataFrame(
        {
            "recorded_at": [row.recorded_at for row in rows],
            "value": [row.value_float for row in rows],
        }
    )
    frame = frame.dropna(subset=["value"]).sort_values("recorded_at")
    return frame


def _parameters(frame: pd.DataFrame) -> dict[str, Any]:
    values = frame["value"].astype(float).to_numpy()
    timestamps = frame["recorded_at"].map(lambda item: item.timestamp()).to_numpy().reshape(-1, 1)
    model = LinearRegression().fit(timestamps, values)
    median = float(np.median(values))
    mad = float(np.median(np.abs(values - median))) or 1e-9
    return {
        "mean": float(np.mean(values)),
        "std": float(np.std(values)) or 1e-9,
        "median": median,
        "mad": mad,
        "p05": float(np.quantile(values, 0.05)),
        "p95": float(np.quantile(values, 0.95)),
        "slope_per_second": float(model.coef_[0]),
        "intercept": float(model.intercept_),
        "sample_count": int(len(values)),
    }


class MLService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.models = MLModelRepository(session)
        self.predictions = MLPredictionRepository(session)

    async def train(
        self,
        *,
        organization_id: str,
        name: str,
        tag_id: str,
        model_type: str = "statistical_baseline",
        window_days: int = 30,
        actor_user_id: str | None = None,
    ) -> TrainingResult:
        if model_type not in {"statistical_baseline", "trend"}:
            raise BadRequestError("model_type must be statistical_baseline or trend.")
        tag = (
            await self.session.execute(
                select(IndustrialTag).where(
                    IndustrialTag.id == tag_id,
                    IndustrialTag.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if tag is None:
            raise NotFoundError("The industrial tag was not found.")
        end = datetime.now(UTC).replace(tzinfo=None)
        start = end - timedelta(days=window_days)
        rows = list(
            (
                await self.session.execute(
                    select(SensorReading)
                    .where(
                        SensorReading.organization_id == organization_id,
                        SensorReading.tag_id == tag_id,
                        SensorReading.recorded_at >= start,
                        SensorReading.recorded_at <= end,
                    )
                    .order_by(SensorReading.recorded_at)
                )
            )
            .scalars()
            .all()
        )
        if len(rows) < 10:
            raise BadRequestError("At least 10 numeric readings are required to train a model.")
        frame = _frame(rows)
        if len(frame) < 10:
            raise BadRequestError("At least 10 numeric readings are required to train a model.")
        parameters = _parameters(frame)
        split = max(5, int(len(frame) * 0.8))
        train_frame = frame.iloc[:split]
        validation = frame.iloc[split:]
        train_parameters = _parameters(train_frame)
        predicted = (
            train_parameters["intercept"]
            + train_parameters["slope_per_second"]
            * validation["recorded_at"].map(lambda item: item.timestamp()).to_numpy()
        )
        actual = validation["value"].to_numpy()
        metrics = {
            "validation_mae": float(mean_absolute_error(actual, predicted)) if len(actual) else 0.0,
            "validation_r2": float(r2_score(actual, predicted)) if len(actual) > 1 else 0.0,
            "missing_ratio": float(frame["value"].isna().mean()),
            "sample_count": float(len(frame)),
        }
        version = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        model = await self.models.add(
            MLModel(
                organization_id=organization_id,
                name=name,
                model_type=model_type,
                version=version,
                status="active",
                framework="numpy+pandas+scikit-learn",
                feature_names=["value", "recorded_at"],
                parameters_json=parameters,
                metrics_json=metrics,
                training_window_start=start,
                training_window_end=end,
                training_row_count=len(frame),
                trained_at=end,
                created_by_user_id=actor_user_id,
                metadata_json={"tag_key": tag.tag_key, "tag_id": tag.id, "unit": tag.unit},
            )
        )
        return TrainingResult(model=model, metrics=metrics, row_count=len(frame))

    async def predict(
        self,
        *,
        organization_id: str,
        model_id: str,
        values: list[float],
        timestamps: list[datetime] | None = None,
        tag_id: str | None = None,
        actor_user_id: str | None = None,
    ) -> MLPrediction:
        model = await self.models.get(organization_id=organization_id, entity_id=model_id)
        if model is None:
            raise NotFoundError("The ML model was not found.")
        if model.status != "active":
            raise BadRequestError("The ML model is not active.")
        if not values:
            raise BadRequestError("At least one value is required.")
        parameters = model.parameters_json
        if model.model_type == "trend":
            base_times = timestamps or [
                datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=len(values) - index)
                for index in range(len(values))
            ]
            scores = [
                float(
                    abs(
                        value
                        - (
                            parameters["intercept"]
                            + parameters["slope_per_second"] * timestamp.timestamp()
                        )
                    )
                    / max(float(parameters["mad"]), 1e-9)
                )
                for value, timestamp in zip(values, base_times, strict=True)
            ]
        else:
            scores = [
                float(abs(value - float(parameters["mean"])) / max(float(parameters["std"]), 1e-9))
                for value in values
            ]
        score = max(scores)
        confidence = float(min(0.99, 1.0 / (1.0 + np.exp(-(score - 3.0)))))
        prediction = {
            "is_anomaly": score >= 3.0,
            "score": score,
            "threshold": 3.0,
            "method": model.model_type,
            "interpretation": (
                "Statistical outlier; investigate evidence before concluding a machine fault."
                if score >= 3.0
                else "Within the learned baseline."
            ),
            "values": values[-100:],
        }
        return await self.predictions.add(
            MLPrediction(
                organization_id=organization_id,
                model_id=model.id,
                model_version=model.version,
                tag_id=tag_id,
                entity_type="sensor_readings",
                entity_id=tag_id,
                input_source="sensor_readings",
                input_window_start=(timestamps[0] if timestamps else None),
                input_window_end=(timestamps[-1] if timestamps else None),
                input_row_count=len(values),
                prediction_json=prediction,
                score=score,
                confidence=confidence,
                validation_status="validated",
                created_by_user_id=actor_user_id,
            )
        )

    async def list_models(self, *, organization_id: str) -> list[MLModel]:
        return await self.models.list(organization_id=organization_id, limit=100)

    async def list_predictions(
        self, *, organization_id: str, limit: int = 100
    ) -> list[MLPrediction]:
        return await self.predictions.list(organization_id=organization_id, limit=limit)

    async def model_health(self, *, organization_id: str, model_id: str) -> dict[str, Any]:
        model = await self.models.get(organization_id=organization_id, entity_id=model_id)
        if model is None:
            raise NotFoundError("The ML model was not found.")
        recent = await self.predictions.list_for_model(
            organization_id=organization_id, model_id=model.id, limit=100
        )
        return {
            "model_id": model.id,
            "version": model.version,
            "status": model.status,
            "trained_at": model.trained_at,
            "training_row_count": model.training_row_count,
            "metrics": model.metrics_json,
            "feature_names": model.feature_names,
            "predictions": len(recent),
            "anomalies": sum(
                1 for item in recent if (item.prediction_json or {}).get("is_anomaly")
            ),
            "last_prediction_at": recent[0].created_at if recent else None,
        }
