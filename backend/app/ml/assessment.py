"""Data profiling, quality checks and suitability assessment."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import numpy as np

from app.ml.contracts import DatasetProfile, ProductionSeries, SensorSeries


class Suitability(StrEnum):
    SUITABLE = "suitable"
    PARTIALLY_SUITABLE = "partially_suitable"
    INSUFFICIENT_DATA = "insufficient_data"
    UNSUPPORTED_DATA = "unsupported_data"
    INVALID_DATA = "invalid_data"


@dataclass(slots=True)
class AssessmentResult:
    status: Suitability
    reasons: list[str]
    recommendations: list[str]
    profile: DatasetProfile
    method: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "reason": " ".join(self.reasons) if self.reasons else None,
            "reasons": self.reasons,
            "recommended_action": self.recommendations[0] if self.recommendations else None,
            "recommendations": self.recommendations,
            "method": self.method,
            "profile": self.profile.as_dict(),
        }


def _safe_float(value: float | np.floating[Any] | None) -> float | None:
    if value is None or not np.isfinite(value):
        return None
    return float(value)


def _quantiles(values: np.ndarray[Any, Any]) -> dict[str, float]:
    return {
        "min": float(np.min(values)),
        "p05": float(np.quantile(values, 0.05)),
        "p25": float(np.quantile(values, 0.25)),
        "median": float(np.median(values)),
        "p75": float(np.quantile(values, 0.75)),
        "p95": float(np.quantile(values, 0.95)),
        "max": float(np.max(values)),
        "mean": float(np.mean(values)),
        "std": float(np.std(values)),
    }


def _seasonality_score(
    values: np.ndarray[Any, Any], interval_seconds: float | None
) -> float | None:
    if len(values) < 24 or not interval_seconds or interval_seconds <= 0:
        return None
    lag = max(2, int(round(86400 / interval_seconds)))
    if lag >= len(values) - 2:
        lag = max(2, len(values) // 3)
    a = values[:-lag]
    b = values[lag:]
    if len(a) < 5 or np.std(a) == 0 or np.std(b) == 0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def profile_series(series: SensorSeries) -> DatasetProfile:
    values = np.asarray(series.values, dtype=float)
    timestamps = np.asarray([point.timestamp for point in series.points], dtype="datetime64[ns]")
    quality_counts: dict[str, int] = {}
    for point in series.points:
        quality_counts[point.quality] = quality_counts.get(point.quality, 0) + 1
    invalid = int(np.count_nonzero(~np.isfinite(values)))
    finite = values[np.isfinite(values)]
    if len(finite) == 0:
        return DatasetProfile(
            observation_count=0,
            machine_count=1 if series.machine_id else 0,
            sensor_count=1,
            time_start=None,
            time_end=None,
            sampling_interval_seconds=None,
            missing_percentage=100.0,
            duplicate_percentage=0.0,
            invalid_count=invalid,
            stuck=False,
            stuck_percentage=0.0,
            outlier_count=0,
            variance=None,
            trend_slope=None,
            seasonality_score=None,
            quality_counts=quality_counts,
            unit=series.unit,
            synthetic=series.synthetic,
            limitations=["No finite numeric observations were available."],
        )
    unique_timestamps = len(set(timestamps.tolist()))
    duplicate_percentage = (
        max(0.0, (len(timestamps) - unique_timestamps) / len(timestamps) * 100.0)
        if len(timestamps)
        else 0.0
    )
    diffs = np.diff(np.sort(timestamps.astype("int64"))) / 1e9
    interval = float(np.median(diffs)) if len(diffs) else None
    expected = (
        max(1.0, (float(timestamps.max() - timestamps.min()) / 1e9) / interval + 1)
        if interval and interval > 0
        else len(timestamps)
    )
    missing_percentage = max(0.0, (expected - unique_timestamps) / expected * 100.0)
    zero_diffs = np.diff(finite)
    stuck_percentage = (
        float(np.count_nonzero(np.isclose(zero_diffs, 0.0)) / len(zero_diffs) * 100.0)
        if len(zero_diffs)
        else 0.0
    )
    q25, q75 = np.quantile(finite, [0.25, 0.75])
    iqr = q75 - q25
    outliers = int(np.count_nonzero((finite < q25 - 1.5 * iqr) | (finite > q75 + 1.5 * iqr)))
    seconds = np.asarray([point.timestamp.timestamp() for point in series.points], dtype=float)
    slope = None
    if len(finite) >= 3 and np.ptp(seconds) > 0:
        slope = float(np.polyfit(seconds, values, 1)[0])
    limitations: list[str] = []
    if missing_percentage > 20:
        limitations.append("More than 20% of expected timestamps are missing.")
    if duplicate_percentage > 0:
        limitations.append("Duplicate timestamps were observed and are excluded from statistics.")
    if stuck_percentage > 95:
        limitations.append(
            "The signal is almost constant; this can be legitimate machine behaviour "
            "or a stuck sensor."
        )
    return DatasetProfile(
        observation_count=len(finite),
        machine_count=1 if series.machine_id else 0,
        sensor_count=1,
        time_start=series.points[0].timestamp if series.points else None,
        time_end=series.points[-1].timestamp if series.points else None,
        sampling_interval_seconds=interval,
        missing_percentage=round(missing_percentage, 2),
        duplicate_percentage=round(duplicate_percentage, 2),
        invalid_count=invalid,
        stuck=stuck_percentage > 95 and len(finite) >= 10,
        stuck_percentage=round(stuck_percentage, 2),
        outlier_count=outliers,
        variance=_safe_float(float(np.var(finite))),
        trend_slope=slope,
        seasonality_score=_seasonality_score(finite, interval),
        distribution=_quantiles(finite),
        quality_counts=quality_counts,
        unit=series.unit,
        synthetic=series.synthetic,
        limitations=limitations,
    )


def assess_series(
    series: SensorSeries,
    *,
    method: str,
    min_points: int,
    max_missing_percentage: float = 50.0,
) -> AssessmentResult:
    profile = profile_series(series)
    reasons: list[str] = []
    recommendations: list[str] = []
    status = Suitability.SUITABLE
    if profile.observation_count == 0:
        return AssessmentResult(
            status=Suitability.INSUFFICIENT_DATA,
            reasons=["No finite numeric observations are available."],
            recommendations=["Collect valid numeric readings before running analysis."],
            profile=profile,
            method=method,
        )
    if profile.observation_count < min_points:
        status = Suitability.INSUFFICIENT_DATA
        reasons.append(
            f"Only {profile.observation_count} observations are available; the "
            f"configured minimum is {min_points}."
        )
        recommendations.append(
            "Collect additional historical readings before analysis or training."
        )
    if (
        profile.invalid_count > 0
        and profile.invalid_count / max(1, profile.observation_count) > 0.5
    ):
        status = Suitability.INVALID_DATA
        reasons.append("More than half of the observations are not finite numeric values.")
        recommendations.append("Correct the source signal or exclude this tag.")
    if profile.missing_percentage > max_missing_percentage:
        if status == Suitability.SUITABLE:
            status = Suitability.PARTIALLY_SUITABLE
        reasons.append(f"{profile.missing_percentage:.1f}% of expected timestamps are missing.")
        recommendations.append("Review historian collection gaps before relying on this result.")
    if profile.duplicate_percentage > 10:
        if status == Suitability.SUITABLE:
            status = Suitability.PARTIALLY_SUITABLE
        reasons.append(f"{profile.duplicate_percentage:.1f}% duplicate timestamps were observed.")
        recommendations.append("Deduplicate readings at the source or use a lower sampling rate.")
    if profile.stuck:
        if status == Suitability.SUITABLE:
            status = Suitability.PARTIALLY_SUITABLE
        reasons.append("The signal is almost constant; verify that the sensor is not stuck.")
    if profile.observation_count >= min_points and profile.variance == 0:
        status = Suitability.PARTIALLY_SUITABLE
        reasons.append("The signal has zero variance, so anomaly separation is not possible.")
    return AssessmentResult(
        status=status,
        reasons=reasons,
        recommendations=recommendations,
        profile=profile,
        method=method,
    )


def assess_production(series: ProductionSeries, *, min_points: int) -> AssessmentResult:
    values = np.asarray([point.units_produced for point in series.points], dtype=float)
    profile = DatasetProfile(
        observation_count=len(values),
        machine_count=1 if series.machine_id else 0,
        sensor_count=1,
        time_start=series.points[0].timestamp if series.points else None,
        time_end=series.points[-1].timestamp if series.points else None,
        sampling_interval_seconds=(
            float(np.median(np.diff([p.timestamp.timestamp() for p in series.points])))
            if len(series.points) > 1
            else None
        ),
        missing_percentage=0.0,
        duplicate_percentage=0.0,
        invalid_count=0,
        stuck=False,
        stuck_percentage=0.0,
        outlier_count=0,
        variance=_safe_float(float(np.var(values))) if len(values) else None,
        trend_slope=(
            float(np.polyfit(range(len(values)), values, 1)[0]) if len(values) >= 3 else None
        ),
        seasonality_score=None,
        distribution=_quantiles(values) if len(values) else {},
        unit="units",
        synthetic=series.synthetic,
        limitations=[],
    )
    if len(values) < min_points:
        return AssessmentResult(
            status=Suitability.INSUFFICIENT_DATA,
            reasons=[
                f"Only {len(values)} production observations are available; the "
                f"configured minimum is {min_points}."
            ],
            recommendations=["Collect additional production history before trend analysis."],
            profile=profile,
            method="production_trend",
        )
    return AssessmentResult(
        status=Suitability.SUITABLE,
        reasons=[],
        recommendations=[],
        profile=profile,
        method="production_trend",
    )


def quality_report(series: SensorSeries) -> dict[str, Any]:
    profile = profile_series(series)
    issues: list[str] = []
    if profile.missing_percentage > 20:
        issues.append("missing_timestamps")
    if profile.duplicate_percentage > 0:
        issues.append("duplicate_timestamps")
    if profile.stuck:
        issues.append("stuck_sensor")
    if profile.invalid_count > 0:
        issues.append("invalid_values")
    if profile.outlier_count > max(3, profile.observation_count * 0.05):
        issues.append("outliers")
    if profile.observation_count < 30:
        issues.append("insufficient_history")
    if profile.quality_counts.get("bad", 0) > 0:
        issues.append("bad_quality_flags")
    return {
        "tag_id": series.tag_id,
        "sensor_name": series.sensor_name,
        "machine_id": series.machine_id,
        "unit": series.unit,
        "status": "attention" if issues else "ok",
        "issues": issues,
        "profile": profile.as_dict(),
        "limitations": "Quality checks are diagnostic; a flat signal is not automatically a fault.",
        "synthetic": series.synthetic,
    }
