"""Feature distribution drift checks.

Drift is a flag only. It never retrains, promotes or changes thresholds.
"""

from __future__ import annotations

from typing import Any

import numpy as np


def reference_distribution(values: list[float] | np.ndarray[Any, Any]) -> dict[str, Any]:
    array = np.asarray(values, dtype=float)
    array = array[np.isfinite(array)]
    if len(array) == 0:
        return {"sample_count": 0}
    return {
        "sample_count": int(len(array)),
        "mean": float(np.mean(array)),
        "std": float(np.std(array)),
        "min": float(np.min(array)),
        "p05": float(np.quantile(array, 0.05)),
        "p25": float(np.quantile(array, 0.25)),
        "median": float(np.median(array)),
        "p75": float(np.quantile(array, 0.75)),
        "p95": float(np.quantile(array, 0.95)),
        "max": float(np.max(array)),
        "quantiles": np.quantile(array, np.linspace(0, 1, 11)).tolist(),
    }


def population_stability_index(
    reference: list[float] | np.ndarray[Any, Any],
    current: list[float] | np.ndarray[Any, Any],
    *,
    buckets: int = 10,
) -> float | None:
    base = np.asarray(reference, dtype=float)
    cur = np.asarray(current, dtype=float)
    base = base[np.isfinite(base)]
    cur = cur[np.isfinite(cur)]
    if len(base) < 30 or len(cur) < 30:
        return None
    edges = np.unique(np.quantile(base, np.linspace(0, 1, buckets + 1)))
    if len(edges) < 3:
        return None
    base_counts, _ = np.histogram(base, bins=edges)
    cur_counts, _ = np.histogram(cur, bins=edges)
    base_pct = np.maximum(base_counts / max(1, len(base)), 1e-6)
    cur_pct = np.maximum(cur_counts / max(1, len(cur)), 1e-6)
    return float(np.sum((cur_pct - base_pct) * np.log(cur_pct / base_pct)))


def ks_statistic(
    reference: list[float] | np.ndarray[Any, Any],
    current: list[float] | np.ndarray[Any, Any],
) -> dict[str, float] | None:
    base = np.asarray(reference, dtype=float)
    cur = np.asarray(current, dtype=float)
    base = base[np.isfinite(base)]
    cur = cur[np.isfinite(cur)]
    if len(base) < 30 or len(cur) < 30:
        return None
    try:
        from scipy.stats import ks_2samp
    except ImportError:
        return None
    result = ks_2samp(base, cur)
    return {"statistic": float(result.statistic), "p_value": float(result.pvalue)}


def detect_drift(
    reference: list[float] | np.ndarray[Any, Any],
    current: list[float] | np.ndarray[Any, Any],
    *,
    feature_name: str = "value",
    psi_threshold: float = 0.2,
    ks_p_threshold: float = 0.05,
) -> dict[str, Any]:
    base = np.asarray(reference, dtype=float)
    cur = np.asarray(current, dtype=float)
    base = base[np.isfinite(base)]
    cur = cur[np.isfinite(cur)]
    if len(base) < 30 or len(cur) < 30:
        return {
            "feature_name": feature_name,
            "status": "insufficient_sample",
            "drift": False,
            "reason": "At least 30 reference and 30 current observations are required.",
            "reference_count": int(len(base)),
            "current_count": int(len(cur)),
        }
    psi = population_stability_index(base, cur)
    ks = ks_statistic(base, cur)
    drift = bool(
        (psi is not None and psi >= psi_threshold) or (ks and ks["p_value"] < ks_p_threshold)
    )
    return {
        "feature_name": feature_name,
        "status": "drift" if drift else "stable",
        "drift": drift,
        "psi": psi,
        "psi_threshold": psi_threshold,
        "ks": ks,
        "ks_p_threshold": ks_p_threshold,
        "reference_count": int(len(base)),
        "current_count": int(len(cur)),
        "reference": reference_distribution(base),
        "current": reference_distribution(cur),
        "limitations": (
            "Drift is a monitoring flag, not evidence of a machine fault or a retraining trigger."
        ),
    }
