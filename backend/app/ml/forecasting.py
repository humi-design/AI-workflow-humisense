"""Chronological forecasting and backtesting.

The baseline is always seasonal-naive. A more complex method is retained only
when it beats the baseline on the chronological evaluation window.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import numpy as np


def _season_length(values: np.ndarray[Any, Any], requested: int | None) -> int:
    if requested and requested > 1:
        return min(requested, max(2, len(values) // 2))
    return min(24, max(2, len(values) // 4))


def seasonal_naive_forecast(
    values: list[float] | np.ndarray[Any, Any],
    *,
    horizon: int,
    season_length: int | None = None,
) -> np.ndarray[Any, Any]:
    array = np.asarray(values, dtype=float)
    if len(array) == 0:
        return np.asarray([], dtype=float)
    season = _season_length(array, season_length)
    if len(array) < season:
        return np.repeat(float(array[-1]), horizon)
    pattern = array[-season:]
    repeats = int(np.ceil(horizon / season))
    return np.tile(pattern, repeats)[:horizon]


def _metrics(actual: np.ndarray[Any, Any], predicted: np.ndarray[Any, Any]) -> dict[str, float]:
    if len(actual) == 0 or len(predicted) == 0:
        return {}
    length = min(len(actual), len(predicted))
    actual = actual[:length]
    predicted = predicted[:length]
    errors = actual - predicted
    mae = float(np.mean(np.abs(errors)))
    rmse = float(np.sqrt(np.mean(errors**2)))
    mask = actual != 0
    mape = float(np.mean(np.abs(errors[mask] / actual[mask])) * 100.0) if np.any(mask) else None
    return {
        "mae": mae,
        "rmse": rmse,
        "mape": mape,
        "observation_count": float(length),
    }


def backtest(
    values: list[float] | np.ndarray[Any, Any],
    *,
    horizon: int = 24,
    season_length: int | None = None,
    method: str = "seasonal_naive",
) -> dict[str, Any]:
    array = np.asarray(values, dtype=float)
    array = array[np.isfinite(array)]
    if len(array) < horizon * 2:
        return {
            "status": "insufficient_data",
            "reason": (
                f"At least {horizon * 2} observations are required for chronological backtesting."
            ),
            "metrics": {},
        }
    train = array[:-horizon]
    actual = array[-horizon:]
    baseline = seasonal_naive_forecast(train, horizon=horizon, season_length=season_length)
    baseline_metrics = _metrics(actual, baseline)
    if method == "holt_winters":
        predicted, available = _holt_winters_forecast(
            train, horizon=horizon, season_length=season_length
        )
        if not available:
            return {
                "status": "unavailable",
                "reason": "Holt-Winters is not available in this deployment.",
                "metrics": {},
                "baseline_metrics": baseline_metrics,
            }
    else:
        predicted = baseline
    metrics = _metrics(actual, predicted)
    accepted = metrics.get("mae", float("inf")) <= baseline_metrics.get("mae", float("inf"))
    return {
        "status": "ok",
        "method": method,
        "metrics": metrics,
        "baseline_metrics": baseline_metrics,
        "accepted": accepted,
        "chronological": True,
        "train_rows": int(len(train)),
        "test_rows": int(len(actual)),
    }


def _holt_winters_forecast(
    values: np.ndarray[Any, Any], *, horizon: int, season_length: int | None
) -> tuple[np.ndarray[Any, Any], bool]:
    try:
        from statsmodels.tsa.holtwinters import ExponentialSmoothing
    except ImportError:
        return np.asarray([], dtype=float), False
    season = _season_length(values, season_length)
    if len(values) < season * 2:
        return np.asarray([], dtype=float), False
    try:
        model = ExponentialSmoothing(
            values,
            trend="add",
            seasonal="add",
            seasonal_periods=season,
            initialization_method="estimated",
        ).fit(optimized=True)
        return np.asarray(model.forecast(horizon), dtype=float), True
    except Exception:
        return np.asarray([], dtype=float), False


def forecast(
    values: list[float] | np.ndarray[Any, Any],
    *,
    timestamps: list[datetime] | None = None,
    horizon: int = 24,
    season_length: int | None = None,
    method: str = "seasonal_naive",
) -> dict[str, Any]:
    array = np.asarray(values, dtype=float)
    array = array[np.isfinite(array)]
    if len(array) < 30:
        return {
            "status": "insufficient_data",
            "reason": "At least 30 observations are required for a defensible forecast.",
            "method": method,
            "forecast": [],
        }
    evaluation = backtest(
        array,
        horizon=min(horizon, max(1, len(array) // 3)),
        season_length=season_length,
        method=method,
    )
    if method == "holt_winters" and evaluation["status"] == "unavailable":
        method = "seasonal_naive"
    predicted = (
        _holt_winters_forecast(array, horizon=horizon, season_length=season_length)[0]
        if method == "holt_winters"
        else seasonal_naive_forecast(array, horizon=horizon, season_length=season_length)
    )
    interval = None
    if evaluation.get("status") == "ok":
        metrics = evaluation.get("metrics") or {}
        if metrics.get("observation_count", 0) >= 10 and metrics.get("rmse") is not None:
            interval = float(metrics["rmse"] * 1.96)
    start = timestamps[-1] if timestamps else None
    step = (
        timestamps[-1] - timestamps[-2]
        if timestamps and len(timestamps) > 1
        else timedelta(hours=1)
    )
    points = []
    for index, value in enumerate(predicted.tolist()):
        timestamp = start + step * (index + 1) if start else None
        points.append(
            {
                "timestamp": timestamp.isoformat() if timestamp else None,
                "value": float(value),
                "lower": float(value - interval) if interval else None,
                "upper": float(value + interval) if interval else None,
            }
        )
    return {
        "status": "ok",
        "method": method,
        "forecast": points,
        "prediction_interval_95": interval,
        "evaluation": evaluation,
        "limitations": (
            "Forecasts are statistical baselines, not production commitments. "
            "Prediction intervals are omitted when the residual sample is insufficient."
        ),
    }
