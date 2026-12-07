"""ML model training, prediction and monitoring routes."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import DbSessionDep, SettingsDep, require_permission
from app.core.metrics import METRICS
from app.ml.pipeline import MLService
from app.ml.registry import ModelRegistryService, model_dict
from app.schemas.ai_platform import MLPredictRequest, MLTrainRequest
from app.security import Principal
from app.services.permissions import ML_MANAGE, ML_READ

router = APIRouter(tags=["ml"])
MLReader = Annotated[Principal, Depends(require_permission(ML_READ))]
MLManager = Annotated[Principal, Depends(require_permission(ML_MANAGE))]


def _model_read(model: Any) -> dict[str, Any]:
    return {
        "id": model.id,
        "name": model.name,
        "model_type": model.model_type,
        "version": model.version,
        "status": model.status,
        "framework": model.framework,
        "feature_names": model.feature_names,
        "parameters_json": model.parameters_json,
        "metrics_json": model.metrics_json,
        "training_window_start": model.training_window_start,
        "training_window_end": model.training_window_end,
        "training_row_count": model.training_row_count,
        "trained_at": model.trained_at,
        "metadata_json": model.metadata_json,
        "created_at": model.created_at,
    }


def _prediction_read(prediction: Any) -> dict[str, Any]:
    return {
        "id": prediction.id,
        "model_id": prediction.model_id,
        "model_version": prediction.model_version,
        "tag_id": prediction.tag_id,
        "input_window_start": prediction.input_window_start,
        "input_window_end": prediction.input_window_end,
        "input_row_count": prediction.input_row_count,
        "prediction_json": prediction.prediction_json,
        "score": prediction.score,
        "confidence": prediction.confidence,
        "validation_status": prediction.validation_status,
        "created_at": prediction.created_at,
    }


@router.get("/ml/models", summary="List ML models")
async def list_models(
    principal: MLReader,
    session: DbSessionDep,
    settings: SettingsDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    models = await ModelRegistryService(session, settings).list_models(
        organization_id=principal.organization_id, limit=limit
    )
    return [model_dict(model) for model in models]


@router.post(
    "/ml/models/train",
    status_code=status.HTTP_201_CREATED,
    summary="Train an industrial ML model",
)
async def train_model(
    payload: MLTrainRequest,
    principal: MLManager,
    session: DbSessionDep,
) -> dict[str, Any]:
    result = await MLService(session).train(
        organization_id=principal.organization_id,
        name=payload.name,
        tag_id=payload.tag_id,
        model_type=payload.model_type,
        window_days=payload.window_days,
        actor_user_id=principal.user_id,
    )
    METRICS.increment("humisense_ml_predictions_total", {"model_type": result.model.model_type})
    return {**_model_read(result.model), "training_metrics": result.metrics}


@router.get("/ml/models/{model_id}/health", summary="ML model health")
async def model_health(model_id: str, principal: MLReader, session: DbSessionDep) -> dict[str, Any]:
    return await MLService(session).model_health(
        organization_id=principal.organization_id, model_id=model_id
    )


@router.post("/ml/models/{model_id}/predict", summary="Score values with an ML model")
async def predict(
    model_id: str,
    payload: MLPredictRequest,
    principal: MLReader,
    session: DbSessionDep,
) -> dict[str, Any]:
    prediction = await MLService(session).predict(
        organization_id=principal.organization_id,
        model_id=model_id,
        values=payload.values,
        timestamps=payload.timestamps,
        tag_id=payload.tag_id,
        actor_user_id=principal.user_id,
    )
    METRICS.increment(
        "humisense_ml_predictions_total",
        {"model_type": prediction.prediction_json.get("method", "unknown")},
    )
    return _prediction_read(prediction)


@router.get("/ml/predictions", summary="List ML predictions")
async def list_predictions(
    principal: MLReader,
    session: DbSessionDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    predictions = await MLService(session).list_predictions(
        organization_id=principal.organization_id, limit=limit
    )
    return [_prediction_read(prediction) for prediction in predictions]
