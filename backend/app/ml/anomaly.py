"""Statistical and ML anomaly detection methods."""

from __future__ import annotations

import io
from typing import Any

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest

from app.ml.contracts import ProductionSeries, SensorSeries
from app.ml.features import build_sensor_features, production_features


def robust_zscore(
    values: list[float] | np.ndarray[Any, Any],
    *,
    window: int | None = None,
    threshold: float = 3.5,
    min_points: int = 30,
) -> dict[str, Any]:
    array = np.asarray(values, dtype=float)
    array = array[np.isfinite(array)]
    if len(array) < min_points:
        return {
            "status": "insufficient_data",
            "method": "robust_zscore",
            "reason": f"At least {min_points} finite observations are required.",
            "scores": [],
            "is_anomaly": [],
        }
    window = min(max(window or len(array), min_points), len(array))
    scores: list[float] = []
    flags: list[bool] = []
    medians: list[float] = []
    mads: list[float] = []
    for index in range(len(array)):
        start = max(0, index - window + 1)
        baseline = array[start : index + 1]
        median = float(np.median(baseline))
        mad = float(np.median(np.abs(baseline - median)))
        if mad <= 0:
            # A zero MAD is common for flat signals. Fall back to the mean
            # absolute deviation, then declare no score if still constant.
            mad = float(np.mean(np.abs(baseline - median)))
        if mad <= 0:
            scores.append(0.0)
            flags.append(False)
        else:
            score = float(abs(array[index] - median) / (1.4826 * mad))
            scores.append(score)
            flags.append(score >= threshold)
        medians.append(median)
        mads.append(mad)
    return {
        "status": "ok",
        "method": "robust_zscore",
        "threshold": threshold,
        "window": window,
        "scores": scores,
        "is_anomaly": flags,
        "median": medians,
        "mad": mads,
        "baseline_median": float(np.median(array)),
        "baseline_mad": float(np.median(np.abs(array - np.median(array)))),
        "observation_count": len(array),
        "anomaly_count": int(sum(flags)),
    }


def ewma_scores(
    values: list[float] | np.ndarray[Any, Any],
    *,
    alpha: float = 0.3,
    baseline: int = 30,
    threshold: float = 3.0,
    min_points: int = 30,
) -> dict[str, Any]:
    array = np.asarray(values, dtype=float)
    array = array[np.isfinite(array)]
    if len(array) < min_points:
        return {
            "status": "insufficient_data",
            "method": "ewma",
            "reason": f"At least {min_points} finite observations are required.",
            "scores": [],
            "is_anomaly": [],
        }
    baseline = min(max(baseline, 10), len(array))
    seed = array[:baseline]
    mean = float(np.mean(seed))
    variance = float(np.var(seed))
    scores: list[float] = []
    flags: list[bool] = []
    means: list[float] = []
    for value in array:
        mean = alpha * float(value) + (1.0 - alpha) * mean
        variance = alpha * (float(value) - mean) ** 2 + (1.0 - alpha) * variance
        sigma = max(float(np.sqrt(variance)), 1e-9)
        score = abs(float(value) - mean) / sigma
        scores.append(score)
        flags.append(score >= threshold)
        means.append(mean)
    return {
        "status": "ok",
        "method": "ewma",
        "threshold": threshold,
        "alpha": alpha,
        "baseline": baseline,
        "scores": scores,
        "is_anomaly": flags,
        "ewma_mean": means,
        "observation_count": len(array),
        "anomaly_count": int(sum(flags)),
    }


def fit_isolation_forest(
    series: SensorSeries,
    *,
    contamination: float = 0.05,
    n_estimators: int = 100,
    min_points: int = 200,
) -> dict[str, Any]:
    frame = build_sensor_features(series)
    feature_columns = [
        column
        for column in ("value", "lag_1", "diff_1", "rolling_mean", "rolling_std", "ema")
        if column in frame
    ]
    frame = frame.dropna(subset=feature_columns)
    if len(frame) < min_points:
        return {
            "status": "insufficient_data",
            "method": "isolation_forest",
            "reason": f"At least {min_points} complete feature rows are required.",
        }
    model = IsolationForest(
        n_estimators=max(10, min(n_estimators, 1000)),
        contamination=min(max(contamination, 0.001), 0.5),
        random_state=42,
        n_jobs=1,
    )
    model.fit(frame[feature_columns].to_numpy())
    raw_scores = -model.score_samples(frame[feature_columns].to_numpy())
    predictions = model.predict(frame[feature_columns].to_numpy())
    buffer = io.BytesIO()
    joblib.dump({"model": model, "features": feature_columns}, buffer)
    return {
        "status": "ok",
        "method": "isolation_forest",
        "features": feature_columns,
        "artifact_bytes": buffer.getvalue(),
        "scores": raw_scores.tolist(),
        "is_anomaly": [bool(value == -1) for value in predictions],
        "observation_count": int(len(frame)),
        "training_start": frame["timestamp"].iloc[0].isoformat(),
        "training_end": frame["timestamp"].iloc[-1].isoformat(),
        "contamination": float(model.contamination),
    }


def score_isolation_forest(
    artifact: bytes | dict[str, Any], series: SensorSeries
) -> dict[str, Any]:
    loaded = artifact if isinstance(artifact, dict) else joblib.load(io.BytesIO(artifact))
    model: IsolationForest = loaded["model"]
    features: list[str] = loaded["features"]
    frame = build_sensor_features(series).dropna(subset=features)
    if frame.empty:
        return {
            "status": "insufficient_data",
            "method": "isolation_forest",
            "reason": "No complete feature rows were available.",
        }
    scores = -model.score_samples(frame[features].to_numpy())
    predictions = model.predict(frame[features].to_numpy())
    return {
        "status": "ok",
        "method": "isolation_forest",
        "features": features,
        "scores": scores.tolist(),
        "is_anomaly": [bool(value == -1) for value in predictions],
        "observation_count": int(len(frame)),
    }


def production_trend(series: ProductionSeries) -> dict[str, Any]:
    features = production_features(series)
    if not features:
        return {
            "status": "insufficient_data",
            "method": "production_trend",
            "reason": "No production observations were available.",
        }
    values = np.asarray([point.units_produced for point in series.points], dtype=float)
    timestamps = [point.timestamp for point in series.points]
    change_points: list[dict[str, Any]] = []
    if len(values) >= 4:
        diffs = np.diff(values)
        threshold = max(float(np.std(diffs)) * 1.5, 1.0)
        for index, diff in enumerate(diffs, start=1):
            if abs(float(diff)) >= threshold:
                change_points.append(
                    {
                        "timestamp": timestamps[index].isoformat(),
                        "change": float(diff),
                        "direction": "increase" if diff > 0 else "decrease",
                    }
                )
    rolling = [
        {
            "timestamp": point.timestamp.isoformat(),
            "throughput": float(point.units_produced),
            "rejection_rate": (
                float(point.units_rejected or 0.0) / float(point.units_produced)
                if point.units_produced > 0
                else None
            ),
        }
        for point in series.points
    ]
    return {
        "status": "ok",
        "method": "production_trend",
        **features,
        "change_points": change_points[:20],
        "rolling": rolling[-200:],
        "limitations": "Observed production changes do not prove a machine failure.",
    }
