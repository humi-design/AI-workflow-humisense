"""Inference orchestration, provenance logging and finding generation."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BadRequestError, NotFoundError
from app.core.logging import get_request_id
from app.ml.adapter import IndustrialDataAdapter
from app.ml.anomaly import (
    ewma_scores,
    production_trend,
    robust_zscore,
    score_isolation_forest,
)
from app.ml.assessment import assess_series, profile_series
from app.ml.contracts import FindingDraft, SensorSeries
from app.ml.findings import FindingsService
from app.ml.forecasting import forecast, seasonal_naive_forecast
from app.ml.registry import ModelRegistryService
from app.models.ml import MLInferenceLog
from app.models.platform import MLModel
from app.repositories.base import utcnow


def _severity(score: float | None) -> str:
    if score is None:
        return "informational"
    if score >= 6.0:
        return "critical"
    if score >= 4.5:
        return "high"
    if score >= 3.5:
        return "medium"
    if score >= 2.5:
        return "low"
    return "informational"


def _feature_hash(schema: dict[str, Any], values: list[float]) -> str:
    payload = json.dumps({"schema": schema, "values": values[-500:]}, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _anomaly_draft(
    *,
    organization_id: str,
    series: SensorSeries,
    result: dict[str, Any],
    profile: dict[str, Any],
    model: MLModel | None,
) -> FindingDraft | None:
    flags = result.get("is_anomaly") or []
    if not any(flags):
        return None
    scores = result.get("scores") or []
    index = max(
        range(len(flags)),
        key=lambda item: (bool(flags[item]), scores[item] if item < len(scores) else 0.0),
    )
    point = series.points[index] if index < len(series.points) else series.points[-1]
    score = float(scores[index]) if index < len(scores) else None
    evidence = {
        "tenant_id": organization_id,
        "observed": {
            "value": point.value,
            "timestamp": point.timestamp.isoformat(),
            "unit": series.unit,
        },
        "calculated": {
            "score": score,
            "threshold": result.get("threshold"),
            "baseline_median": result.get("baseline_median"),
            "baseline_mad": result.get("baseline_mad"),
            "method": result.get("method"),
        },
        "model_output": {"is_anomaly": True, "anomaly_count": result.get("anomaly_count")},
        "analysis_window": {
            "start": series.points[0].timestamp.isoformat(),
            "end": series.points[-1].timestamp.isoformat(),
            "observation_count": len(series.points),
        },
        "data_quality": profile.get("quality_counts", {}),
        "hypothesis": None,
        "unknown": ["Whether this statistical outlier corresponds to a physical fault."],
    }
    return FindingDraft(
        finding_type="anomaly",
        severity=_severity(score),
        machine_id=series.machine_id,
        tag_id=series.tag_id,
        sensor_name=series.sensor_name,
        score=score,
        evidence=evidence,
        model_name=model.name if model else "robust_zscore",
        model_version=model.version if model else None,
        detected_at=point.timestamp,
        confidence_note=(
            "Statistical outlier relative to the observed baseline; it is not a confirmed failure."
        ),
        limitations=(
            "A statistical anomaly does not establish a root cause, remaining useful life or "
            "the need for maintenance. Correlate with operational context and inspect the asset."
        ),
        synthetic=series.synthetic,
        dedupe_key=(
            f"anomaly:{series.machine_id or 'unknown'}:{series.tag_id}:{result.get('method')}"
        ),
    )


class InferenceService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.adapter = IndustrialDataAdapter(session, settings)
        self.registry = ModelRegistryService(session, settings)
        self.findings = FindingsService(session, settings)

    async def _resolve_model(
        self,
        *,
        organization_id: str,
        name: str | None,
        machine_id: str | None,
        tag_id: str | None,
    ) -> MLModel | None:
        if not name:
            return None
        conditions = [
            MLModel.organization_id == organization_id,
            MLModel.name == name,
            MLModel.status.in_(("active", "shadow")),
        ]
        if tag_id:
            conditions.extend([MLModel.tag_id == tag_id, MLModel.scope_type == "tag"])
        elif machine_id:
            conditions.append(MLModel.machine_id == machine_id)
        else:
            conditions.append(MLModel.scope_type == "global")
        return (
            await self.session.execute(
                select(MLModel)
                .where(*conditions)
                .order_by((MLModel.status == "active").desc(), MLModel.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def _log(
        self,
        *,
        organization_id: str,
        request_id: str,
        machine_id: str | None,
        tag_id: str | None,
        model: MLModel | None,
        inference_type: str,
        start: datetime | None,
        end: datetime | None,
        schema: dict[str, Any],
        values: list[float],
        output: dict[str, Any],
        status: str,
        error_category: str | None,
        latency_ms: float,
        synthetic: bool,
        score: float | None = None,
    ) -> MLInferenceLog:
        item = MLInferenceLog(
            organization_id=organization_id,
            request_id=request_id,
            machine_id=machine_id,
            tag_id=tag_id,
            model_id=model.id if model else None,
            model_version=model.version if model else None,
            inference_type=inference_type,
            input_window_start=start,
            input_window_end=end,
            feature_schema_json=schema,
            feature_hash=_feature_hash(schema, values),
            output_json=output,
            score=score,
            latency_ms=latency_ms,
            status=status,
            error_category=error_category,
            synthetic=synthetic,
        )
        self.session.add(item)
        await self.session.flush()
        return item

    async def _anomaly_series(
        self,
        *,
        organization_id: str,
        series: SensorSeries,
        method: str,
        model: MLModel | None,
        request_id: str,
        start: datetime | None,
        end: datetime | None,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        assessment = assess_series(
            series, method=method, min_points=self.settings.ml_min_anomaly_points
        )
        schema = {"features": ["value"], "unit": series.unit, "tag_id": series.tag_id}
        if assessment.status.value != "suitable":
            await self._log(
                organization_id=organization_id,
                request_id=request_id,
                machine_id=series.machine_id,
                tag_id=series.tag_id,
                model=model,
                inference_type="anomaly",
                start=start,
                end=end,
                schema=schema,
                values=series.values,
                output=assessment.as_dict(),
                status="skipped",
                error_category=assessment.status.value,
                latency_ms=(time.perf_counter() - started) * 1000,
                synthetic=series.synthetic,
            )
            return {
                "tag_id": series.tag_id,
                "sensor_name": series.sensor_name,
                "status": assessment.status.value,
                "reason": " ".join(assessment.reasons),
                "recommended_action": (
                    assessment.recommendations[0] if assessment.recommendations else None
                ),
                "assessment": assessment.as_dict(),
                "anomaly_count": 0,
                "findings": [],
                "scores": [],
                "is_anomaly": [],
            }
        series_model = model
        if series_model and series_model.tag_id and series_model.tag_id != series.tag_id:
            series_model = None
        shadow = bool(series_model and series_model.status == "shadow")
        if method == "isolation_forest":
            if (
                series_model is None
                or not series_model.artifact_path
                or not series_model.artifact_checksum_sha256
            ):
                await self._log(
                    organization_id=organization_id,
                    request_id=request_id,
                    machine_id=series.machine_id,
                    tag_id=series.tag_id,
                    model=series_model,
                    inference_type="anomaly",
                    start=start,
                    end=end,
                    schema=schema,
                    values=series.values,
                    output={"status": "not_trained"},
                    status="failed",
                    error_category="not_trained",
                    latency_ms=(time.perf_counter() - started) * 1000,
                    synthetic=series.synthetic,
                )
                return {
                    "tag_id": series.tag_id,
                    "sensor_name": series.sensor_name,
                    "status": "not_trained",
                    "reason": "Isolation Forest requires an active, checksum-verified model.",
                    "assessment": assessment.as_dict(),
                    "anomaly_count": 0,
                    "findings": [],
                    "scores": [],
                    "is_anomaly": [],
                }
            loaded = self.registry.artifacts.load_joblib(
                series_model.artifact_path, series_model.artifact_checksum_sha256
            )
            if isinstance(loaded, dict) and "model" in loaded:
                result = score_isolation_forest(loaded, series)
            else:
                result = {"status": "invalid_model", "method": "isolation_forest"}
        elif method == "ewma":
            result = ewma_scores(series.values, min_points=self.settings.ml_min_anomaly_points)
        else:
            result = robust_zscore(series.values, min_points=self.settings.ml_min_anomaly_points)
        latency = (time.perf_counter() - started) * 1000
        output = {
            "status": result.get("status", "ok"),
            "method": result.get("method"),
            "threshold": result.get("threshold"),
            "anomaly_count": result.get("anomaly_count", 0),
            "scores": result.get("scores", [])[-200:],
            "is_anomaly": result.get("is_anomaly", [])[-200:],
            "observation_count": result.get("observation_count", len(series.points)),
            "shadow": shadow,
        }
        await self._log(
            organization_id=organization_id,
            request_id=request_id,
            machine_id=series.machine_id,
            tag_id=series.tag_id,
            model=series_model,
            inference_type="anomaly",
            start=series.points[0].timestamp,
            end=series.points[-1].timestamp,
            schema=schema,
            values=series.values,
            output=output,
            status="completed",
            error_category=None,
            latency_ms=latency,
            synthetic=series.synthetic,
            score=max(result.get("scores") or [0.0]),
        )
        finding = None
        draft = _anomaly_draft(
            organization_id=organization_id,
            series=series,
            result=result,
            profile=profile_series(series).as_dict(),
            model=series_model,
        )
        if draft:
            finding = await self.findings.create(draft, shadow=shadow)
        output["findings"] = [finding.id] if finding else []
        output["assessment"] = assessment.as_dict()
        output["tag_id"] = series.tag_id
        output["sensor_name"] = series.sensor_name
        return output

    async def anomaly(
        self,
        *,
        organization_id: str,
        machine_id: str | None = None,
        tag_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        method: str = "robust_zscore",
        model_name: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        request_id = request_id or get_request_id() or "ml-anomaly"
        model = await self._resolve_model(
            organization_id=organization_id,
            name=model_name,
            machine_id=machine_id,
            tag_id=tag_id,
        )
        series_list = await self.adapter.load_series(
            organization_id=organization_id,
            machine_id=machine_id,
            tag_id=tag_id,
            start=start,
            end=end,
        )
        if not series_list:
            await self._log(
                organization_id=organization_id,
                request_id=request_id,
                machine_id=machine_id,
                tag_id=tag_id,
                model=model,
                inference_type="anomaly",
                start=start,
                end=end,
                schema={"features": ["value"]},
                values=[],
                output={"status": "insufficient_data", "reason": "No numeric readings were found."},
                status="failed",
                error_category="no_data",
                latency_ms=0.0,
                synthetic=False,
            )
            raise BadRequestError("No numeric readings were found for the requested scope.")
        results = [
            await self._anomaly_series(
                organization_id=organization_id,
                series=series,
                method=method,
                model=model,
                request_id=request_id,
                start=start,
                end=end,
            )
            for series in series_list
        ]
        completed = [item for item in results if item["status"] == "ok"]
        findings = [finding_id for item in results for finding_id in item["findings"]]
        if len(results) == 1 and not completed:
            first = results[0]
            if first["status"] == "not_trained":
                raise BadRequestError(
                    "Isolation Forest requires an active, checksum-verified model."
                )
            return first
        status = "ok" if completed else results[0]["status"]
        if completed and len(completed) < len(results):
            status = "partial"
        return {
            "status": status,
            "method": method,
            "sensors_analyzed": len(results),
            "anomaly_count": sum(int(item.get("anomaly_count", 0)) for item in results),
            "findings": findings,
            "results": results,
            "scores": results[0].get("scores", [])[-200:],
            "is_anomaly": results[0].get("is_anomaly", [])[-200:],
            "observation_count": sum(
                int((item.get("assessment") or {}).get("profile", {}).get("observation_count", 0))
                for item in results
            ),
            "assessment": results[0].get("assessment"),
            "shadow": any((item.get("shadow") or False) for item in results),
        }

    async def forecast(
        self,
        *,
        organization_id: str,
        machine_id: str | None = None,
        tag_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        horizon: int | None = None,
        model_name: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        request_id = request_id or get_request_id() or "ml-forecast"
        started = time.perf_counter()
        model = await self._resolve_model(
            organization_id=organization_id,
            name=model_name,
            machine_id=machine_id,
            tag_id=tag_id,
        )
        shadow = bool(model and model.status == "shadow")
        series_list = await self.adapter.load_series(
            organization_id=organization_id,
            machine_id=machine_id,
            tag_id=tag_id,
            start=start,
            end=end,
        )
        if not series_list:
            raise BadRequestError("No numeric readings were found for the requested scope.")
        series = series_list[0]
        assessment = assess_series(
            series, method="forecast", min_points=self.settings.ml_min_forecast_points
        )
        schema = {"features": ["value"], "tag_id": series.tag_id}
        if assessment.status.value != "suitable":
            await self._log(
                organization_id=organization_id,
                request_id=request_id,
                machine_id=series.machine_id,
                tag_id=series.tag_id,
                model=model,
                inference_type="forecast",
                start=start,
                end=end,
                schema=schema,
                values=series.values,
                output=assessment.as_dict(),
                status="skipped",
                error_category=assessment.status.value,
                latency_ms=(time.perf_counter() - started) * 1000,
                synthetic=series.synthetic,
            )
            return {
                "status": assessment.status.value,
                "reason": " ".join(assessment.reasons),
                "assessment": assessment.as_dict(),
                "forecast": [],
            }
        forecast_method = (
            model.model_type
            if model and model.model_type in {"seasonal_naive", "holt_winters"}
            else "seasonal_naive"
        )
        result = forecast(
            series.values,
            timestamps=series.timestamps,
            horizon=min(horizon or self.settings.ml_forecast_horizon, 1000),
            method=forecast_method,
        )
        latency = (time.perf_counter() - started) * 1000
        await self._log(
            organization_id=organization_id,
            request_id=request_id,
            machine_id=series.machine_id,
            tag_id=series.tag_id,
            model=model,
            inference_type="forecast",
            start=series.points[0].timestamp,
            end=series.points[-1].timestamp,
            schema=schema,
            values=series.values,
            output=result,
            status="completed" if result.get("status") == "ok" else "skipped",
            error_category=None if result.get("status") == "ok" else result.get("status"),
            latency_ms=latency,
            synthetic=series.synthetic,
        )
        finding = None
        evaluation = result.get("evaluation") or {}
        metrics = evaluation.get("metrics") or {}
        if result.get("status") == "ok" and len(series.values) >= 30:
            predicted = float(seasonal_naive_forecast(series.values[:-1], horizon=1)[0])
            actual = series.values[-1]
            threshold = max(float(metrics.get("rmse") or 0.0) * 2.0, 1e-9)
            if predicted is not None and abs(actual - float(predicted)) >= threshold:
                draft = FindingDraft(
                    finding_type="forecast_deviation",
                    severity="medium",
                    machine_id=series.machine_id,
                    tag_id=series.tag_id,
                    sensor_name=series.sensor_name,
                    score=float(abs(actual - float(predicted))),
                    evidence={
                        "tenant_id": organization_id,
                        "observed": {
                            "value": actual,
                            "timestamp": series.timestamps[-1].isoformat(),
                        },
                        "calculated": {
                            "forecast": float(predicted),
                            "absolute_deviation": float(abs(actual - float(predicted))),
                            "threshold": threshold,
                            "method": result.get("method"),
                        },
                        "model_output": {"forecast": result.get("forecast", [])[-5:]},
                        "analysis_window": {
                            "start": series.timestamps[0].isoformat(),
                            "end": series.timestamps[-1].isoformat(),
                        },
                        "data_quality": profile_series(series).quality_counts,
                        "hypothesis": None,
                        "unknown": ["Whether the deviation reflects a real process change."],
                    },
                    model_name=model.name if model else "seasonal_naive",
                    model_version=model.version if model else None,
                    detected_at=series.timestamps[-1],
                    confidence_note="Forecast deviation relative to a chronological baseline.",
                    limitations=(
                        "A forecast deviation is a statistical signal, not proof of a fault. "
                        "Prediction intervals may be unavailable for short histories."
                    ),
                    synthetic=series.synthetic,
                    dedupe_key=(
                        f"forecast_deviation:{series.machine_id or 'unknown'}:{series.tag_id}"
                    ),
                )
                finding = await self.findings.create(draft, shadow=shadow)
        result["findings"] = [finding.id] if finding else []
        result["assessment"] = assessment.as_dict()
        return result

    async def production(
        self,
        *,
        organization_id: str,
        machine_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        request_id = request_id or get_request_id() or "ml-production"
        started = time.perf_counter()
        series = await self.adapter.load_production(
            organization_id=organization_id, machine_id=machine_id, start=start, end=end
        )
        result = production_trend(series)
        await self._log(
            organization_id=organization_id,
            request_id=request_id,
            machine_id=machine_id,
            tag_id=None,
            model=None,
            inference_type="production_trend",
            start=series.points[0].timestamp if series.points else start,
            end=series.points[-1].timestamp if series.points else end,
            schema={"features": ["units_produced", "units_rejected"]},
            values=[point.units_produced for point in series.points],
            output=result,
            status="completed" if result.get("status") == "ok" else "skipped",
            error_category=None if result.get("status") == "ok" else result.get("status"),
            latency_ms=(time.perf_counter() - started) * 1000,
            synthetic=series.synthetic,
        )
        return result

    async def classify(
        self,
        *,
        organization_id: str,
        machine_id: str | None = None,
        tag_id: str | None = None,
        model_name: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        request_id = request_id or get_request_id() or "ml-classify"
        model = await self._resolve_model(
            organization_id=organization_id,
            name=model_name,
            machine_id=machine_id,
            tag_id=tag_id,
        )
        if (
            model is None
            or model.status not in {"active", "shadow"}
            or model.model_type
            not in {
                "downtime_classifier",
                "quality_classifier",
            }
        ):
            result = {
                "status": "not_trained",
                "reason": (
                    "The available labelled dataset does not meet the minimum "
                    "training requirements."
                ),
                "prediction": None,
                "probability": None,
            }
            await self._log(
                organization_id=organization_id,
                request_id=request_id,
                machine_id=machine_id,
                tag_id=tag_id,
                model=model,
                inference_type="classification",
                start=None,
                end=None,
                schema={"features": []},
                values=[],
                output=result,
                status="skipped",
                error_category="not_trained",
                latency_ms=0.0,
                synthetic=False,
            )
            return result
        raise BadRequestError(
            "Supervised classifier execution is not enabled until a validated "
            "classifier is registered."
        )

    async def drift(
        self,
        *,
        organization_id: str,
        machine_id: str,
        tag_id: str | None = None,
        reference_days: int = 7,
    ) -> dict[str, Any]:
        from datetime import timedelta

        from app.ml.drift import detect_drift

        model = await self._resolve_model(
            organization_id=organization_id,
            name=None,
            machine_id=machine_id,
            tag_id=tag_id,
        )
        if model is None:
            model = (
                await self.session.execute(
                    select(MLModel)
                    .where(
                        MLModel.organization_id == organization_id,
                        MLModel.machine_id == machine_id,
                        MLModel.status == "active",
                    )
                    .order_by(MLModel.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
        if model is None:
            raise NotFoundError("No active model is registered for drift monitoring.")
        end = utcnow()
        midpoint = end - timedelta(days=reference_days)
        reference_series = await self.adapter.load_series(
            organization_id=organization_id,
            machine_id=machine_id,
            tag_id=tag_id or model.tag_id,
            start=midpoint - timedelta(days=reference_days),
            end=midpoint,
        )
        current_series = await self.adapter.load_series(
            organization_id=organization_id,
            machine_id=machine_id,
            tag_id=tag_id or model.tag_id,
            start=midpoint,
            end=end,
        )
        if not reference_series or not current_series:
            return {
                "status": "insufficient_data",
                "reason": "Reference and current windows both require numeric readings.",
                "model_id": model.id,
                "model_version": model.version,
            }
        result = detect_drift(reference_series[0].values, current_series[0].values)
        result["model_id"] = model.id
        result["model_version"] = model.version
        return result
