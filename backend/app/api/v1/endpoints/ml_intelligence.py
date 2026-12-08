"""Layer 06 ML intelligence API."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select

from app.api.deps import DbSessionDep, SettingsDep, require_permission
from app.core.errors import BadRequestError, NotFoundError
from app.ml.adapter import IndustrialDataAdapter
from app.ml.assessment import assess_production, assess_series, quality_report
from app.ml.findings import FindingsService, finding_dict
from app.ml.inference import InferenceService
from app.ml.methods import recommend_method
from app.ml.registry import ModelRegistryService, model_dict
from app.ml.training import TrainingService
from app.models.ml import (
    MLDataQualityReport,
    MLFinding,
    MLMethodRecommendation,
    MLTrainingJob,
)
from app.models.platform import MLModel
from app.repositories.base import utcnow
from app.schemas.ml_intelligence import (
    AnomalyInferenceRequest,
    AssessmentRequest,
    ClassificationInferenceRequest,
    CopilotFindingsResponse,
    FeedbackRequest,
    ForecastInferenceRequest,
    MethodRecommendationRequest,
    ProductionInferenceRequest,
    PromoteRequest,
    TrainRequest,
)
from app.security import Principal
from app.services.permissions import ML_MANAGE, ML_OPERATE, ML_READ

router = APIRouter(tags=["ml-intelligence"])
MLReader = Annotated[Principal, Depends(require_permission(ML_READ))]
MLOperator = Annotated[Principal, Depends(require_permission(ML_OPERATE))]
MLManager = Annotated[Principal, Depends(require_permission(ML_MANAGE))]


def _job_dict(job: MLTrainingJob) -> dict[str, Any]:
    return {
        "job_id": job.id,
        "tenant_id": job.organization_id,
        "model_name": job.model_name,
        "model_type": job.model_type,
        "status": job.status,
        "progress": job.progress,
        "requested_by": job.requested_by_user_id,
        "started_at": job.started_at,
        "completed_at": job.completed_at,
        "result": job.result_json,
        "error_category": job.error_category,
        "error_message": job.error_message,
        "created_at": job.created_at,
    }


def _quality_dict(report: MLDataQualityReport) -> dict[str, Any]:
    return {
        "report_id": report.id,
        "machine_id": report.machine_id,
        "tag_id": report.tag_id,
        "sensor_name": report.sensor_name,
        "status": report.status,
        "observation_count": report.observation_count,
        "missing_percentage": report.missing_percentage,
        "duplicate_percentage": report.duplicate_percentage,
        "invalid_count": report.invalid_count,
        "stuck": report.stuck,
        "outlier_count": report.outlier_count,
        "sampling_interval_seconds": report.sampling_interval_seconds,
        "variance": report.variance,
        "quality": report.quality_json,
        "evidence": report.evidence_json,
        "limitations": report.limitations,
        "window_start": report.window_start,
        "window_end": report.window_end,
        "created_at": report.created_at,
    }


def _persist_quality(
    report: dict[str, Any],
    *,
    organization_id: str,
    machine_id: str | None,
    tag_id: str | None,
    sensor_name: str | None,
    window_start: datetime | None,
    window_end: datetime | None,
) -> MLDataQualityReport:
    profile = report.get("profile", {})
    return MLDataQualityReport(
        organization_id=organization_id,
        machine_id=machine_id,
        tag_id=tag_id,
        sensor_name=sensor_name,
        report_type="profile",
        status=report.get("status", "ok"),
        window_start=window_start,
        window_end=window_end,
        observation_count=int(profile.get("observation_count", 0)),
        missing_percentage=profile.get("missing_percentage"),
        duplicate_percentage=profile.get("duplicate_percentage"),
        invalid_count=int(profile.get("invalid_count", 0)),
        stuck=bool(profile.get("stuck", False)),
        outlier_count=int(profile.get("outlier_count", 0)),
        sampling_interval_seconds=profile.get("sampling_interval_seconds"),
        variance=profile.get("variance"),
        quality_json=report,
        evidence_json={"issues": report.get("issues", []), "profile": profile},
        limitations=report.get("limitations"),
    )


@router.post("/ml/assessment", summary="Profile industrial data and assess suitability")
async def assess(
    payload: AssessmentRequest,
    principal: MLReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    adapter = IndustrialDataAdapter(session, settings)
    if payload.objective in {"production_trend", "throughput", "rejection_rate"}:
        if not payload.machine_id:
            raise BadRequestError("machine_id is required for production assessment.")
        production = await adapter.load_production(
            organization_id=principal.organization_id,
            machine_id=payload.machine_id,
            start=payload.start,
            end=payload.end,
        )
        assessment = assess_production(production, min_points=10)
        session.add(
            MLDataQualityReport(
                organization_id=principal.organization_id,
                machine_id=payload.machine_id,
                report_type="production",
                status=assessment.status.value,
                window_start=payload.start,
                window_end=payload.end,
                observation_count=assessment.profile.observation_count,
                variance=assessment.profile.variance,
                quality_json=assessment.as_dict(),
                evidence_json=assessment.profile.as_dict(),
                limitations=(
                    "Production counts are derived from numeric tags and do not "
                    "establish machine health."
                ),
            )
        )
        return {
            "status": assessment.status.value,
            "objective": payload.objective,
            "assessment": assessment.as_dict(),
            "datasets": [],
        }
    series_list = await adapter.load_series(
        organization_id=principal.organization_id,
        machine_id=payload.machine_id,
        tag_id=payload.tag_id,
        start=payload.start,
        end=payload.end,
    )
    if not series_list:
        raise BadRequestError("No numeric readings were found for the requested scope.")
    results = []
    overall = "suitable"
    rank = {
        "invalid_data": 4,
        "unsupported_data": 3,
        "insufficient_data": 2,
        "partially_suitable": 1,
        "suitable": 0,
    }
    for series in series_list:
        assessment = assess_series(
            series, method=payload.objective, min_points=settings.ml_min_anomaly_points
        )
        if rank.get(assessment.status.value, 0) > rank.get(overall, 0):
            overall = assessment.status.value
        quality = quality_report(series)
        session.add(
            _persist_quality(
                quality,
                organization_id=principal.organization_id,
                machine_id=series.machine_id,
                tag_id=series.tag_id,
                sensor_name=series.sensor_name,
                window_start=payload.start,
                window_end=payload.end,
            )
        )
        results.append(
            {
                "tag_id": series.tag_id,
                "machine_id": series.machine_id,
                "sensor_name": series.sensor_name,
                "unit": series.unit,
                "synthetic": series.synthetic,
                "assessment": assessment.as_dict(),
                "quality": quality,
            }
        )
    return {"status": overall, "objective": payload.objective, "datasets": results}


@router.post("/ml/method-recommendations", summary="Recommend a defensible analytical method")
async def method_recommendations(
    payload: MethodRecommendationRequest,
    principal: MLReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    adapter = IndustrialDataAdapter(session, settings)
    if payload.objective in {"production_trend", "throughput", "rejection_rate"}:
        if not payload.machine_id:
            raise BadRequestError("machine_id is required for production recommendations.")
        production = await adapter.load_production(
            organization_id=principal.organization_id,
            machine_id=payload.machine_id,
            start=payload.start,
            end=payload.end,
        )
        assessment = assess_production(production, min_points=10)
        recommendation = recommend_method(assessment.profile, objective=payload.objective)
        session.add(
            MLMethodRecommendation(
                organization_id=principal.organization_id,
                machine_id=payload.machine_id,
                objective=payload.objective,
                dataset_profile_json=assessment.profile.as_dict(),
                recommended_method=recommendation.recommended_method,
                reason=recommendation.reason,
                minimum_data_requirement=recommendation.minimum_data_requirement,
                suitability=recommendation.suitability,
                expected_output=recommendation.expected_output,
                limitations=recommendation.limitations,
                training_possible=recommendation.training_possible,
            )
        )
        return {"status": assessment.status.value, "recommendations": [recommendation.as_dict()]}
    series_list = await adapter.load_series(
        organization_id=principal.organization_id,
        machine_id=payload.machine_id,
        tag_id=payload.tag_id,
        start=payload.start,
        end=payload.end,
    )
    if not series_list:
        raise BadRequestError("No numeric readings were found for the requested scope.")
    recommendations = []
    for series in series_list:
        assessment = assess_series(
            series, method=payload.objective, min_points=settings.ml_min_anomaly_points
        )
        recommendation = recommend_method(
            assessment.profile,
            objective=payload.objective,
            labelled_rows=payload.labelled_rows,
            positive_labels=payload.positive_labels,
            negative_labels=payload.negative_labels,
            existing_model=payload.existing_model,
        )
        session.add(
            MLMethodRecommendation(
                organization_id=principal.organization_id,
                machine_id=series.machine_id,
                objective=payload.objective,
                dataset_profile_json=assessment.profile.as_dict(),
                recommended_method=recommendation.recommended_method,
                reason=recommendation.reason,
                minimum_data_requirement=recommendation.minimum_data_requirement,
                suitability=recommendation.suitability,
                expected_output=recommendation.expected_output,
                limitations=recommendation.limitations,
                training_possible=recommendation.training_possible,
            )
        )
        recommendations.append(
            {
                "tag_id": series.tag_id,
                "machine_id": series.machine_id,
                "sensor_name": series.sensor_name,
                "assessment_status": assessment.status.value,
                **recommendation.as_dict(),
            }
        )
    return {"status": "ok", "recommendations": recommendations}


@router.get("/ml/data-quality/{machine_id}", summary="Per-sensor data quality reports")
async def data_quality(
    machine_id: str,
    principal: MLReader,
    session: DbSessionDep,
    settings: SettingsDep,
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
) -> dict[str, Any]:
    adapter = IndustrialDataAdapter(session, settings)
    series_list = await adapter.load_series(
        organization_id=principal.organization_id,
        machine_id=machine_id,
        start=start,
        end=end,
    )
    if not series_list:
        raise NotFoundError("No numeric readings were found for this machine.")
    items = []
    for series in series_list:
        report = quality_report(series)
        session.add(
            _persist_quality(
                report,
                organization_id=principal.organization_id,
                machine_id=series.machine_id,
                tag_id=series.tag_id,
                sensor_name=series.sensor_name,
                window_start=start,
                window_end=end,
            )
        )
        items.append(
            {
                **report,
                "machine_id": series.machine_id,
                "sensor_name": series.sensor_name,
                "unit": series.unit,
                "sampling_interval_seconds": report["profile"].get("sampling_interval_seconds"),
                "missing_percentage": report["profile"].get("missing_percentage"),
                "duplicate_percentage": report["profile"].get("duplicate_percentage"),
            }
        )
    return {"machine_id": machine_id, "items": items}


@router.post("/ml/inference/anomaly", summary="Run anomaly inference")
async def anomaly_inference(
    payload: AnomalyInferenceRequest,
    principal: MLOperator,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await InferenceService(session, settings).anomaly(
        organization_id=principal.organization_id,
        machine_id=payload.machine_id,
        tag_id=payload.tag_id,
        start=payload.start,
        end=payload.end,
        method=payload.method,
        model_name=payload.model_name,
    )


@router.post("/ml/inference/forecast", summary="Run forecast inference")
async def forecast_inference(
    payload: ForecastInferenceRequest,
    principal: MLOperator,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await InferenceService(session, settings).forecast(
        organization_id=principal.organization_id,
        machine_id=payload.machine_id,
        tag_id=payload.tag_id,
        start=payload.start,
        end=payload.end,
        horizon=payload.horizon,
        model_name=payload.model_name,
    )


@router.post("/ml/inference/classify", summary="Run classification inference")
async def classification_inference(
    payload: ClassificationInferenceRequest,
    principal: MLOperator,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await InferenceService(session, settings).classify(
        organization_id=principal.organization_id,
        machine_id=payload.machine_id,
        tag_id=payload.tag_id,
        model_name=payload.model_name,
    )


@router.post("/ml/inference/production", summary="Analyze production throughput and trend")
async def production_inference(
    payload: ProductionInferenceRequest,
    principal: MLOperator,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await InferenceService(session, settings).production(
        organization_id=principal.organization_id,
        machine_id=payload.machine_id,
        start=payload.start,
        end=payload.end,
    )


@router.get("/ml/findings", summary="List structured findings")
async def list_findings(
    principal: MLReader,
    session: DbSessionDep,
    settings: SettingsDep,
    machine_id: str | None = None,
    site: str | None = None,
    production_line_id: str | None = None,
    sensor_name: str | None = None,
    finding_type: str | None = None,
    severity: str | None = None,
    finding_status: str | None = Query(default=None, alias="status"),
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict[str, Any]:
    service = FindingsService(session, settings)
    findings = await service.list_findings(
        organization_id=principal.organization_id,
        machine_id=machine_id,
        site=site,
        production_line_id=production_line_id,
        sensor_name=sensor_name,
        finding_type=finding_type,
        severity=severity,
        status=finding_status,
        start=start,
        end=end,
        limit=limit,
        offset=offset,
    )
    total = await service.count_findings(
        organization_id=principal.organization_id,
        machine_id=machine_id,
        site=site,
        production_line_id=production_line_id,
        sensor_name=sensor_name,
        finding_type=finding_type,
        severity=severity,
        status=finding_status,
        start=start,
        end=end,
    )
    return {
        "items": [finding_dict(item) for item in findings],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/ml/findings/{finding_id}", summary="Get a structured finding")
async def get_finding(
    finding_id: str, principal: MLReader, session: DbSessionDep, settings: SettingsDep
) -> dict[str, Any]:
    finding = await FindingsService(session, settings).get(
        organization_id=principal.organization_id, finding_id=finding_id
    )
    return finding_dict(finding)


@router.post("/ml/findings/{finding_id}/feedback", summary="Submit finding feedback")
async def submit_feedback(
    finding_id: str,
    payload: FeedbackRequest,
    principal: MLOperator,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    item = await FindingsService(session, settings).feedback(
        organization_id=principal.organization_id,
        finding_id=finding_id,
        user_id=principal.user_id,
        role=principal.roles[0] if principal.roles else None,
        value=payload.feedback,
        comment=payload.comment,
    )
    return {
        "feedback_id": item.id,
        "finding_id": item.finding_id,
        "feedback": item.feedback,
        "comment": item.comment,
        "created_at": item.created_at,
    }


@router.post("/ml/findings/{finding_id}/acknowledge", summary="Acknowledge a finding")
async def acknowledge_finding(
    finding_id: str,
    principal: MLOperator,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    finding = await FindingsService(session, settings).acknowledge(
        organization_id=principal.organization_id,
        finding_id=finding_id,
        user_id=principal.user_id,
    )
    return finding_dict(finding)


@router.post("/ml/findings/{finding_id}/resolve", summary="Resolve a finding")
async def resolve_finding(
    finding_id: str,
    principal: MLOperator,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    finding = await FindingsService(session, settings).resolve(
        organization_id=principal.organization_id,
        finding_id=finding_id,
        user_id=principal.user_id,
    )
    return finding_dict(finding)


@router.get("/ml/models/{model_name}/versions", summary="List model versions")
async def list_model_versions(
    model_name: str, principal: MLReader, session: DbSessionDep, settings: SettingsDep
) -> list[dict[str, Any]]:
    models = await ModelRegistryService(session, settings).versions(
        organization_id=principal.organization_id, name=model_name
    )
    return [model_dict(model) for model in models]


@router.get("/ml/models/{model_name}/versions/{version}", summary="Get a model version")
async def get_model_version(
    model_name: str,
    version: str,
    principal: MLReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    model = await ModelRegistryService(session, settings).get_version(
        organization_id=principal.organization_id, name=model_name, version=version
    )
    return model_dict(model)


@router.post(
    "/ml/models/{model_name}/train",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue model training",
)
async def train_model(
    model_name: str,
    payload: TrainRequest,
    principal: MLManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    job = await TrainingService(session, settings).create_job(
        organization_id=principal.organization_id,
        model_name=model_name,
        model_type=payload.model_type,
        config={
            "machine_id": payload.machine_id,
            "tag_id": payload.tag_id,
            "window_days": payload.window_days,
            "labelled_rows": payload.labelled_rows,
            "positive_labels": payload.positive_labels,
            "negative_labels": payload.negative_labels,
        },
        requested_by_user_id=principal.user_id,
    )
    return _job_dict(job)


@router.post("/ml/models/{model_name}/versions/{version}/promote", summary="Promote a model")
async def promote_model(
    model_name: str,
    version: str,
    payload: PromoteRequest,
    principal: MLManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    model = await ModelRegistryService(session, settings).promote(
        organization_id=principal.organization_id,
        name=model_name,
        version=version,
        target_status=payload.target_status,
        actor_user_id=principal.user_id,
    )
    return model_dict(model)


@router.post("/ml/models/{model_name}/versions/{version}/rollback", summary="Roll back a model")
async def rollback_model(
    model_name: str,
    version: str,
    principal: MLManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    model = await ModelRegistryService(session, settings).rollback(
        organization_id=principal.organization_id,
        name=model_name,
        version=version,
        actor_user_id=principal.user_id,
    )
    return model_dict(model)


@router.post("/ml/models/{model_name}/versions/{version}/retire", summary="Retire a model")
async def retire_model(
    model_name: str,
    version: str,
    principal: MLManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    model = await ModelRegistryService(session, settings).retire(
        organization_id=principal.organization_id,
        name=model_name,
        version=version,
        actor_user_id=principal.user_id,
    )
    return model_dict(model)


@router.get("/ml/drift/{machine_id}", summary="Compare current data with the model reference")
async def drift(
    machine_id: str,
    principal: MLReader,
    session: DbSessionDep,
    settings: SettingsDep,
    tag_id: str | None = None,
    reference_days: int = Query(default=7, ge=1, le=90),
) -> dict[str, Any]:
    return await InferenceService(session, settings).drift(
        organization_id=principal.organization_id,
        machine_id=machine_id,
        tag_id=tag_id,
        reference_days=reference_days,
    )


@router.get("/ml/feedback/summary", summary="Aggregated finding feedback")
async def feedback_summary(
    principal: MLReader, session: DbSessionDep, settings: SettingsDep
) -> dict[str, Any]:
    return await FindingsService(session, settings).feedback_summary(
        organization_id=principal.organization_id
    )


@router.get("/ml/training-jobs/{job_id}", summary="Get a training job")
async def training_job(job_id: str, principal: MLReader, session: DbSessionDep) -> dict[str, Any]:
    job = (
        await session.execute(
            select(MLTrainingJob).where(
                MLTrainingJob.id == job_id,
                MLTrainingJob.organization_id == principal.organization_id,
            )
        )
    ).scalar_one_or_none()
    if job is None:
        raise NotFoundError("The training job was not found.")
    return _job_dict(job)


@router.get("/ml/overview", summary="ML intelligence dashboard overview")
async def overview(
    principal: MLReader, session: DbSessionDep, settings: SettingsDep
) -> dict[str, Any]:
    org = principal.organization_id
    findings = await FindingsService(session, settings).summary(organization_id=org)
    machines = (
        await session.execute(
            select(func.count(func.distinct(MLDataQualityReport.machine_id))).where(
                MLDataQualityReport.organization_id == org
            )
        )
    ).scalar_one()
    sensors = (
        await session.execute(
            select(func.count(func.distinct(MLDataQualityReport.tag_id))).where(
                MLDataQualityReport.organization_id == org
            )
        )
    ).scalar_one()
    active_models = (
        await session.execute(
            select(func.count())
            .select_from(MLModel)
            .where(MLModel.organization_id == org, MLModel.status == "active")
        )
    ).scalar_one()
    drift_alerts = (
        await session.execute(
            select(func.count())
            .select_from(MLFinding)
            .where(
                MLFinding.organization_id == org,
                MLFinding.finding_type == "drift",
                MLFinding.status != "resolved",
            )
        )
    ).scalar_one()
    last_report = (
        await session.execute(
            select(MLDataQualityReport.created_at)
            .where(MLDataQualityReport.organization_id == org)
            .order_by(MLDataQualityReport.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    synthetic_findings = (
        await session.execute(
            select(func.count())
            .select_from(MLFinding)
            .where(MLFinding.organization_id == org, MLFinding.synthetic.is_(True))
        )
    ).scalar_one()
    return {
        "machines_assessed": int(machines),
        "sensors_analyzed": int(sensors),
        "active_models": int(active_models),
        "open_findings": findings["open_findings"],
        "high_severity_findings": findings["high_severity_findings"],
        "suppressed_findings": findings["suppressed_findings"],
        "drift_alerts": int(drift_alerts),
        "last_analysis_at": last_report,
        "synthetic_data_visible": int(synthetic_findings) > 0,
    }


@router.get("/ml/copilot/findings", summary="Stable Copilot findings contract")
async def copilot_findings(
    principal: MLReader,
    session: DbSessionDep,
    settings: SettingsDep,
    machine_id: str | None = None,
    finding_type: str | None = None,
    status_filter: str | None = Query(default="open", alias="status"),
    limit: int = Query(default=25, ge=1, le=100),
) -> CopilotFindingsResponse:
    findings = await FindingsService(session, settings).list_findings(
        organization_id=principal.organization_id,
        machine_id=machine_id,
        finding_type=finding_type,
        status=status_filter,
        limit=limit,
    )
    return CopilotFindingsResponse(
        findings=[finding_dict(item) for item in findings],
        generated_at=utcnow(),
    )


@router.get("/ml/health", summary="ML engine health")
async def ml_health(
    principal: MLReader, session: DbSessionDep, settings: SettingsDep
) -> dict[str, Any]:
    queued = (
        await session.execute(
            select(func.count())
            .select_from(MLTrainingJob)
            .where(
                MLTrainingJob.organization_id == principal.organization_id,
                MLTrainingJob.status.in_(("queued", "running")),
            )
        )
    ).scalar_one()
    active = (
        await session.execute(
            select(func.count())
            .select_from(MLModel)
            .where(
                MLModel.organization_id == principal.organization_id,
                MLModel.status == "active",
            )
        )
    ).scalar_one()
    return {
        "status": "ok",
        "artifact_store_configured": bool(settings.ml_artifact_path),
        "active_models": int(active),
        "queued_training_jobs": int(queued),
        "llm_dependency": False,
        "advisory_only": True,
        "optional_dependencies": {
            "statsmodels": _module_available("statsmodels"),
            "flaml": _module_available("flaml"),
            "scipy": _module_available("scipy"),
        },
    }


def _module_available(name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(name) is not None
