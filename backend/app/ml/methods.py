"""Deterministic industrial method selection.

The recommendation is based on the objective, the profile and label
availability. It never calls an LLM.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.ml.assessment import Suitability
from app.ml.contracts import DatasetProfile


@dataclass(slots=True)
class MethodRecommendation:
    objective: str
    recommended_method: str | None
    reason: str
    minimum_data_requirement: str
    suitability: str
    expected_output: str
    limitations: str
    training_possible: bool
    alternatives: list[str] = field(default_factory=list)
    profile: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "objective": self.objective,
            "recommended_method": self.recommended_method,
            "reason": self.reason,
            "minimum_data_requirement": self.minimum_data_requirement,
            "suitability": self.suitability,
            "expected_output": self.expected_output,
            "limitations": self.limitations,
            "training_possible": self.training_possible,
            "alternatives": self.alternatives,
            "dataset_profile": self.profile,
        }


def recommend_method(
    profile: DatasetProfile,
    *,
    objective: str,
    labelled_rows: int = 0,
    positive_labels: int = 0,
    negative_labels: int = 0,
    existing_model: bool = False,
) -> MethodRecommendation:
    objective = objective.lower()
    profile_dict = profile.as_dict()
    if existing_model:
        return MethodRecommendation(
            objective=objective,
            recommended_method="customer_model_adapter",
            reason="A customer-provided model was declared for this scope.",
            minimum_data_requirement="Input rows must match the declared feature schema.",
            suitability=Suitability.SUITABLE.value,
            expected_output="Customer model output validated against its declared schema.",
            limitations="Only approved artifacts with a verified SHA-256 checksum may be loaded.",
            training_possible=False,
            alternatives=["robust_zscore"],
            profile=profile_dict,
        )
    if objective in {"quality_prediction", "downtime_risk"}:
        if labelled_rows < 200 or positive_labels < 20 or negative_labels < 20:
            return MethodRecommendation(
                objective=objective,
                recommended_method=None,
                reason=(
                    "Supervised training requires at least 200 verified labelled rows with "
                    "at least 20 positive and 20 negative examples."
                ),
                minimum_data_requirement="200 labelled rows; 20 positive; 20 negative.",
                suitability=Suitability.INSUFFICIENT_DATA.value,
                expected_output=(
                    "Not trained. No probability will be returned until eligibility passes."
                ),
                limitations="Labels must be verified, consistent and chronologically validated.",
                training_possible=False,
                alternatives=[],
                profile=profile_dict,
            )
        return MethodRecommendation(
            objective=objective,
            recommended_method="supervised_classifier",
            reason="Verified labels and class balance meet the initial eligibility threshold.",
            minimum_data_requirement="200 labelled rows; 20 positive; 20 negative.",
            suitability=Suitability.SUITABLE.value,
            expected_output="Calibrated class probability with chronological evaluation metrics.",
            limitations="Requires leakage checks and a held-out chronological test period.",
            training_possible=True,
            alternatives=["isolation_forest"],
            profile=profile_dict,
        )
    if objective in {"production_trend", "throughput", "rejection_rate"}:
        if profile.observation_count < 10:
            return MethodRecommendation(
                objective=objective,
                recommended_method=None,
                reason="Production history is insufficient for trend analysis.",
                minimum_data_requirement="10 production observations.",
                suitability=Suitability.INSUFFICIENT_DATA.value,
                expected_output="No trend will be reported.",
                limitations="Production counts must be available as numeric readings.",
                training_possible=False,
                profile=profile_dict,
            )
        return MethodRecommendation(
            objective=objective,
            recommended_method="production_trend",
            reason=(
                "Production observations are available for throughput and rejection-rate analysis."
            ),
            minimum_data_requirement="10 production observations.",
            suitability=Suitability.SUITABLE.value,
            expected_output=(
                "Throughput, rejection rate, rolling trend and change-point indicators."
            ),
            limitations="A production change does not prove a machine fault.",
            training_possible=False,
            alternatives=["seasonal_naive"],
            profile=profile_dict,
        )
    if objective in {"forecast", "production_forecast", "sensor_forecast"}:
        if profile.observation_count < 30:
            return MethodRecommendation(
                objective=objective,
                recommended_method=None,
                reason="At least 30 observations are required for a defensible baseline forecast.",
                minimum_data_requirement="30 observations with chronological order.",
                suitability=Suitability.INSUFFICIENT_DATA.value,
                expected_output="No forecast will be reported.",
                limitations="Prediction intervals are omitted when statistically unsupported.",
                training_possible=False,
                profile=profile_dict,
            )
        return MethodRecommendation(
            objective=objective,
            recommended_method="seasonal_naive",
            reason="A seasonal-naive baseline is defensible for the available history.",
            minimum_data_requirement="30 observations; two seasonal cycles for seasonal-naive.",
            suitability=Suitability.SUITABLE.value,
            expected_output=(
                "Point forecast, baseline comparison and chronological backtest metrics."
            ),
            limitations="More complex forecasts are accepted only when they beat the baseline.",
            training_possible=False,
            alternatives=["holt_winters"],
            profile=profile_dict,
        )
    if profile.observation_count < 30:
        return MethodRecommendation(
            objective=objective or "anomaly",
            recommended_method=None,
            reason="At least 30 observations are required for stable anomaly baselines.",
            minimum_data_requirement="30 numeric observations.",
            suitability=Suitability.INSUFFICIENT_DATA.value,
            expected_output="No anomaly score will be generated.",
            limitations="Insufficient history cannot support a reliable baseline.",
            training_possible=False,
            profile=profile_dict,
        )
    alternatives = ["ewma"]
    if profile.observation_count >= 200:
        alternatives.append("isolation_forest")
    return MethodRecommendation(
        objective=objective or "anomaly",
        recommended_method="robust_zscore",
        reason=(
            "Robust median/MAD scoring is appropriate for an unlabelled numeric sensor series "
            "and is resistant to extreme values."
        ),
        minimum_data_requirement="30 numeric observations.",
        suitability=Suitability.SUITABLE.value,
        expected_output="Anomaly score and threshold flags with the observed baseline.",
        limitations="A statistical anomaly is not proof of equipment failure.",
        training_possible=False,
        alternatives=alternatives,
        profile=profile_dict,
    )
