"""Small dependency-free metrics registry exposed in Prometheus text format."""

from __future__ import annotations

import math
import threading
from collections import defaultdict

_LABEL_ESCAPE = str.maketrans({"\\": r"\\", "\n": r"\n", '"': r"\""})


class MetricsRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._histograms: dict[tuple[str, tuple[tuple[str, str], ...]], list[float]] = defaultdict(
            list
        )
        self._descriptions: dict[str, str] = {}
        self._types: dict[str, str] = {}

    def describe(self, name: str, description: str, metric_type: str = "counter") -> None:
        with self._lock:
            self._descriptions[name] = description
            self._types[name] = metric_type

    def increment(
        self, name: str, labels: dict[str, str] | None = None, value: float = 1.0
    ) -> None:
        key = (name, tuple(sorted((labels or {}).items())))
        with self._lock:
            self._counters[key] += value

    def observe(self, name: str, value: float, labels: dict[str, str] | None = None) -> None:
        key = (name, tuple(sorted((labels or {}).items())))
        with self._lock:
            series = self._histograms[key]
            series.append(value)
            if len(series) > 20000:
                del series[:10000]

    @staticmethod
    def _format_labels(labels: tuple[tuple[str, str], ...]) -> str:
        if not labels:
            return ""
        rendered = ",".join(
            f'{key}="{str(value).translate(_LABEL_ESCAPE)}"' for key, value in labels
        )
        return "{" + rendered + "}"

    def render(self) -> str:
        lines: list[str] = []
        with self._lock:
            counters = dict(self._counters)
            histograms = {key: list(values) for key, values in self._histograms.items()}
            descriptions = dict(self._descriptions)
            types = dict(self._types)
        emitted: set[str] = set()
        for (name, labels), value in sorted(counters.items()):
            if name not in emitted:
                if name in descriptions:
                    lines.append(f"# HELP {name} {descriptions[name]}")
                lines.append(f"# TYPE {name} {types.get(name, 'counter')}")
                emitted.add(name)
            lines.append(f"{name}{self._format_labels(labels)} {value:g}")
        for (name, labels), values in sorted(histograms.items()):
            if name not in emitted:
                if name in descriptions:
                    lines.append(f"# HELP {name} {descriptions[name]}")
                lines.append(f"# TYPE {name} histogram")
                emitted.add(name)
            count = len(values)
            total = sum(values)
            lines.append(f"{name}_count{self._format_labels(labels)} {count}")
            lines.append(f"{name}_sum{self._format_labels(labels)} {total:g}")
            for quantile in (0.5, 0.95, 0.99):
                if not values:
                    continue
                ordered = sorted(values)
                index = min(len(ordered) - 1, max(0, math.ceil(quantile * len(ordered)) - 1))
                label_text = self._format_labels((*labels, ("quantile", str(quantile))))
                lines.append(f"{name}{label_text} {ordered[index]:g}")
        return "\n".join(lines) + ("\n" if lines else "")


METRICS = MetricsRegistry()
METRICS.describe("humisense_http_requests_total", "HTTP requests by method, route and status.")
METRICS.describe("humisense_http_request_duration_seconds", "HTTP request duration.", "histogram")
METRICS.describe("humisense_connector_fetches_total", "Connector fetches by connector and result.")
METRICS.describe("humisense_connector_records_total", "Records ingested by connector.")
METRICS.describe("humisense_llm_requests_total", "LLM requests by provider and result.")
METRICS.describe("humisense_llm_tokens_total", "LLM tokens by provider and direction.")
METRICS.describe(
    "humisense_llm_request_duration_seconds", "LLM request duration by provider.", "histogram"
)
METRICS.describe("humisense_ml_predictions_total", "ML predictions by model type.")
METRICS.describe("humisense_agent_runs_total", "Agent runs by status.")
METRICS.describe("humisense_workflow_runs_total", "Workflow runs by status.")
METRICS.describe("humisense_alerts_fired_total", "Alert events by severity.")


def labels(**values: str) -> dict[str, str]:
    return {key: value for key, value in values.items() if value}


def counter(name: str, value: float = 1.0, **label_values: str) -> None:
    METRICS.increment(name, labels(**label_values), value)


def histogram(name: str, value: float, **label_values: str) -> None:
    METRICS.observe(name, value, labels(**label_values))


def render_metrics() -> str:
    return METRICS.render()


def reset_metrics() -> None:
    """Test helper; production code never calls this."""
    with METRICS._lock:  # noqa: SLF001
        METRICS._counters.clear()  # noqa: SLF001
        METRICS._histograms.clear()  # noqa: SLF001
