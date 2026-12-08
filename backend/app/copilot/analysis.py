"""Deterministic industrial calculations used before any LLM synthesis.

The LLM may explain these values, but it is never the source of a numeric
result. Every function is bounded by the evidence already retrieved.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.ml.contracts import ProductionSeries, SensorSeries


def _rounded(value: float | None, digits: int = 4) -> float | None:
    if value is None or not np.isfinite(value):
        return None
    return round(float(value), digits)


def sensor_summary(series: SensorSeries) -> dict[str, Any]:
    values = np.asarray(series.values, dtype=float)
    if values.size == 0:
        return {
            "tag_id": series.tag_id,
            "tag_key": series.tag_key,
            "sensor_name": series.sensor_name,
            "status": "insufficient_data",
            "reason": "No numeric observations were available.",
        }
    timestamps = series.timestamps
    slope_per_hour = None
    if len(values) >= 3:
        hours = np.asarray(
            [(item - timestamps[0]).total_seconds() / 3600.0 for item in timestamps], dtype=float
        )
        if np.ptp(hours) > 0:
            slope_per_hour = float(np.polyfit(hours, values, 1)[0])
    first = float(values[0])
    latest = float(values[-1])
    change_percent = ((latest - first) / abs(first) * 100.0) if first != 0 else None
    quality_counts: dict[str, int] = {}
    for point in series.points:
        quality_counts[point.quality] = quality_counts.get(point.quality, 0) + 1
    return {
        "tag_id": series.tag_id,
        "tag_key": series.tag_key,
        "sensor_name": series.sensor_name,
        "status": "ok",
        "unit": series.unit,
        "observation_count": int(values.size),
        "window_start": timestamps[0].isoformat(),
        "window_end": timestamps[-1].isoformat(),
        "first_value": _rounded(first),
        "latest_value": _rounded(latest),
        "mean": _rounded(float(np.mean(values))),
        "median": _rounded(float(np.median(values))),
        "minimum": _rounded(float(np.min(values))),
        "maximum": _rounded(float(np.max(values))),
        "std_dev": _rounded(float(np.std(values))),
        "change_percent": _rounded(change_percent, 2),
        "trend_per_hour": _rounded(slope_per_hour, 6),
        "quality_counts": quality_counts,
        "synthetic": series.synthetic,
        "limitations": "Summary statistics describe the retrieved window only.",
    }


def production_summary(series: ProductionSeries) -> dict[str, Any]:
    if not series.points:
        return {
            "status": "insufficient_data",
            "reason": "No production observations were available.",
        }
    produced = np.asarray([point.units_produced for point in series.points], dtype=float)
    rejected = np.asarray([point.units_rejected or 0.0 for point in series.points], dtype=float)
    total_produced = float(np.sum(produced))
    total_rejected = float(np.sum(rejected))
    rejection_rate = (total_rejected / total_produced * 100.0) if total_produced else None
    first = float(produced[0])
    latest = float(produced[-1])
    change_percent = ((latest - first) / abs(first) * 100.0) if first != 0 else None
    return {
        "status": "ok",
        "observation_count": len(series.points),
        "window_start": series.points[0].timestamp.isoformat(),
        "window_end": series.points[-1].timestamp.isoformat(),
        "total_produced": _rounded(total_produced, 2),
        "total_rejected": _rounded(total_rejected, 2),
        "rejection_rate_percent": _rounded(rejection_rate, 2),
        "average_per_observation": _rounded(float(np.mean(produced)), 2),
        "minimum": _rounded(float(np.min(produced)), 2),
        "maximum": _rounded(float(np.max(produced)), 2),
        "first_value": _rounded(first, 2),
        "latest_value": _rounded(latest, 2),
        "change_percent": _rounded(change_percent, 2),
        "synthetic": series.synthetic,
        "limitations": "Production totals are the sum of retrieved buckets, not a shift ledger.",
    }


def compare_sensor_summaries(current: dict[str, Any], previous: dict[str, Any]) -> dict[str, Any]:
    if current.get("status") != "ok" or previous.get("status") != "ok":
        return {"status": "insufficient_data", "reason": "Both windows need observations."}
    current_mean = current.get("mean")
    previous_mean = previous.get("mean")
    change = None
    if current_mean is not None and previous_mean not in (None, 0):
        change = (float(current_mean) - float(previous_mean)) / abs(float(previous_mean)) * 100.0
    return {
        "status": "ok",
        "current_mean": current_mean,
        "previous_mean": previous_mean,
        "mean_change_percent": _rounded(change, 2),
        "current_maximum": current.get("maximum"),
        "previous_maximum": previous.get("maximum"),
        "unit": current.get("unit"),
        "limitations": "A difference between windows is not a cause or a failure diagnosis.",
    }


def compare_production_summaries(
    current: dict[str, Any], previous: dict[str, Any]
) -> dict[str, Any]:
    if current.get("status") != "ok" or previous.get("status") != "ok":
        return {"status": "insufficient_data", "reason": "Both windows need production rows."}
    current_total = current.get("total_produced")
    previous_total = previous.get("total_produced")
    change = None
    if current_total is not None and previous_total not in (None, 0):
        change = (float(current_total) - float(previous_total)) / abs(float(previous_total)) * 100.0
    return {
        "status": "ok",
        "current_total": current_total,
        "previous_total": previous_total,
        "total_change_percent": _rounded(change, 2),
        "current_rejection_rate_percent": current.get("rejection_rate_percent"),
        "previous_rejection_rate_percent": previous.get("rejection_rate_percent"),
        "limitations": "Production comparison depends on the retrieved sampling window.",
    }


def series_correlations(series_list: list[SensorSeries]) -> list[dict[str, Any]]:
    """Return bounded Pearson correlations, explicitly labelled as correlation."""
    usable = [item for item in series_list if len(item.points) >= 5][:8]
    if len(usable) < 2:
        return []
    frame: pd.DataFrame | None = None
    labels: dict[str, str] = {}
    for item in usable:
        label = item.tag_key[:80]
        labels[label] = item.sensor_name
        values = pd.DataFrame(
            {
                "timestamp": [point.timestamp for point in item.points],
                label: [point.value for point in item.points],
            }
        ).sort_values("timestamp")
        if frame is None:
            frame = values
        else:
            frame = pd.merge_asof(
                frame.sort_values("timestamp"),
                values,
                on="timestamp",
                direction="nearest",
                tolerance=pd.Timedelta(minutes=5),
            )
    if frame is None or len(frame) < 5:
        return []
    correlations = frame.drop(columns=["timestamp"]).corr(numeric_only=True)
    result: list[dict[str, Any]] = []
    columns = list(correlations.columns)
    for left_index, left in enumerate(columns):
        for right in columns[left_index + 1 :]:
            value = correlations.loc[left, right]
            if pd.isna(value) or abs(float(value)) < 0.5:
                continue
            result.append(
                {
                    "left_tag": left,
                    "left_sensor": labels.get(left, left),
                    "right_tag": right,
                    "right_sensor": labels.get(right, right),
                    "pearson": _rounded(float(value), 3),
                    "interpretation": "Correlation only; it does not establish causation.",
                }
            )
    return result[:10]


def quality_summary(series_list: list[SensorSeries]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for series in series_list:
        for point in series.points:
            counts[point.quality] = counts.get(point.quality, 0) + 1
    total = sum(counts.values())
    bad = counts.get("bad", 0)
    uncertain = counts.get("uncertain", 0)
    return {
        "total_points": total,
        "quality_counts": counts,
        "bad_percentage": _rounded(bad / total * 100.0, 2) if total else None,
        "uncertain_percentage": _rounded(uncertain / total * 100.0, 2) if total else None,
        "limitations": "Quality labels come from the source readings, not from the Copilot.",
    }
