"""Reusable, leakage-safe industrial feature engineering."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.ml.contracts import ProductionSeries, SensorSeries

FEATURE_LIBRARY: dict[str, dict[str, str]] = {
    "mean": {"kind": "statistical", "description": "Arithmetic mean."},
    "median": {"kind": "statistical", "description": "Median."},
    "std": {"kind": "statistical", "description": "Population standard deviation."},
    "variance": {"kind": "statistical", "description": "Population variance."},
    "min": {"kind": "statistical", "description": "Minimum value."},
    "max": {"kind": "statistical", "description": "Maximum value."},
    "p05": {"kind": "statistical", "description": "5th percentile."},
    "p95": {"kind": "statistical", "description": "95th percentile."},
    "mad": {"kind": "statistical", "description": "Median absolute deviation."},
    "rolling_mean": {"kind": "time_series", "description": "Trailing rolling mean."},
    "rolling_std": {"kind": "time_series", "description": "Trailing rolling standard deviation."},
    "lag_1": {"kind": "time_series", "description": "Previous observation."},
    "diff_1": {"kind": "time_series", "description": "First difference."},
    "ema": {"kind": "time_series", "description": "Exponential moving average."},
    "hour": {"kind": "temporal", "description": "Hour of day."},
    "day_of_week": {"kind": "temporal", "description": "Day of week."},
    "throughput": {"kind": "production", "description": "Units produced per interval."},
    "rejection_rate": {
        "kind": "production",
        "description": "Rejected units divided by produced units.",
    },
}


def statistical_features(values: list[float] | np.ndarray[Any, Any]) -> dict[str, float | None]:
    array = np.asarray(values, dtype=float)
    array = array[np.isfinite(array)]
    if len(array) == 0:
        return {
            name: None
            for name in ("mean", "median", "std", "variance", "min", "max", "p05", "p95", "mad")
        }
    median = float(np.median(array))
    mad = float(np.median(np.abs(array - median)))
    return {
        "mean": float(np.mean(array)),
        "median": median,
        "std": float(np.std(array)),
        "variance": float(np.var(array)),
        "min": float(np.min(array)),
        "max": float(np.max(array)),
        "p05": float(np.quantile(array, 0.05)),
        "p95": float(np.quantile(array, 0.95)),
        "mad": mad,
    }


def build_sensor_features(
    series: SensorSeries, *, window: int = 12, include_time: bool = True
) -> pd.DataFrame:
    frame = pd.DataFrame(
        {
            "timestamp": [point.timestamp for point in series.points],
            "value": [point.value for point in series.points],
        }
    )
    if frame.empty:
        return frame
    frame = (
        frame.drop_duplicates(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)
    )
    frame["lag_1"] = frame["value"].shift(1)
    frame["diff_1"] = frame["value"].diff()
    frame["rolling_mean"] = frame["value"].rolling(window=window, min_periods=1).mean()
    frame["rolling_std"] = frame["value"].rolling(window=window, min_periods=2).std()
    frame["rolling_min"] = frame["value"].rolling(window=window, min_periods=1).min()
    frame["rolling_max"] = frame["value"].rolling(window=window, min_periods=1).max()
    frame["ema"] = frame["value"].ewm(span=window, adjust=False).mean()
    if include_time:
        frame["hour"] = frame["timestamp"].dt.hour
        frame["day_of_week"] = frame["timestamp"].dt.dayofweek
    return frame


def build_production_features(series: ProductionSeries, *, window: int = 12) -> pd.DataFrame:
    frame = pd.DataFrame(
        {
            "timestamp": [point.timestamp for point in series.points],
            "units_produced": [point.units_produced for point in series.points],
            "units_rejected": [point.units_rejected for point in series.points],
        }
    )
    if frame.empty:
        return frame
    frame = frame.sort_values("timestamp").reset_index(drop=True)
    frame["rejection_rate"] = np.where(
        frame["units_produced"] > 0,
        frame["units_rejected"].fillna(0.0) / frame["units_produced"],
        np.nan,
    )
    frame["throughput"] = frame["units_produced"]
    frame["rolling_throughput"] = frame["units_produced"].rolling(window, min_periods=1).mean()
    frame["production_variability"] = frame["units_produced"].rolling(window, min_periods=2).std()
    return frame


def production_features(series: ProductionSeries) -> dict[str, Any]:
    frame = build_production_features(series)
    if frame.empty:
        return {}
    produced = frame["units_produced"]
    rejected = frame["units_rejected"].fillna(0.0)
    return {
        "observation_count": int(len(frame)),
        "units_produced_total": float(produced.sum()),
        "units_rejected_total": float(rejected.sum()),
        "rejection_percentage": float(rejected.sum() / produced.sum() * 100.0)
        if produced.sum() > 0
        else None,
        "mean_throughput": float(produced.mean()),
        "throughput_variability": float(produced.std()) if len(produced) > 1 else 0.0,
        "trend_direction": "increasing"
        if len(produced) >= 3 and produced.iloc[-1] > produced.iloc[0]
        else "decreasing"
        if len(produced) >= 3 and produced.iloc[-1] < produced.iloc[0]
        else "flat",
    }
