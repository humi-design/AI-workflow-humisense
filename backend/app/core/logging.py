"""Structured JSON logging with request correlation.

The standard library is used on purpose: no logging dependency needs to be
installed on constrained hosting such as cPanel.
"""

from __future__ import annotations

import json
import logging
import queue
import re
import sys
import threading
import urllib.request
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from app.core.config import Settings

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def bind_request_id(value: str) -> None:
    _request_id.set(value)


def get_request_id() -> str | None:
    return _request_id.get()


def clear_request_id() -> None:
    _request_id.set(None)


class _ContextFilter(logging.Filter):
    def __init__(self, *, service: str, environment: str) -> None:
        super().__init__()
        self._service = service
        self._environment = environment

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id()
        record.service = self._service
        record.environment = self._environment
        return True


_SECRET_PATTERNS = (
    (re.compile(r"(?i)([a-z][a-z0-9+.-]*://[^:/\s]+:)([^@\s]+)(@)"), r"\1[redacted]\3"),
    (re.compile(r"(?i)(bearer\s+)[a-z0-9._~+/=-]{8,}"), r"\1[redacted]"),
    (re.compile(r"(?i)\b(?:sk|rk|pk)-[a-z0-9_-]{16,}\b"), "[redacted]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[redacted]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "[redacted]"),
    (
        re.compile(
            r"(?i)\b(password|passwd|secret|token|api[_-]?key|authorization)\s*[=:]\s*([^\s,;]+)"
        ),
        r"\1=[redacted]",
    ),
    (re.compile(r"(?i)(x-goog-api-key\s*:\s*)([^\s,;]+)"), r"\1[redacted]"),
)


def redact_text(value: str) -> str:
    redacted = value
    for pattern, replacement in _SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


class JsonFormatter(logging.Formatter):
    """Minimal, dependency-free JSON log formatter."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
            "service": getattr(record, "service", None),
            "environment": getattr(record, "environment", None),
        }
        if getattr(record, "request_id", None):
            payload["request_id"] = record.request_id
        for key in ("method", "path", "status_code", "duration_ms", "client_ip", "event"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str, ensure_ascii=True)


_REDACT = re.compile(r"(password|secret|token|api[_-]?key|authorization|cookie)", re.IGNORECASE)


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: ("[redacted]" if _REDACT.search(str(key)) else _redact(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item) for item in value[:50]]
    if isinstance(value, str) and len(value) > 2000:
        return value[:2000]
    return value


class HttpLogSinkHandler(logging.Handler):
    """Batch JSON logs to an HTTPS aggregation endpoint.

    The sink never blocks application threads and drops records when its queue
    is full. Authentication is optional and sent as a bearer token.
    """

    def __init__(
        self,
        *,
        url: str,
        token: str | None,
        timeout_seconds: float,
        formatter: logging.Formatter,
        capacity: int = 2000,
    ) -> None:
        super().__init__()
        if not url.startswith("https://"):
            raise ValueError("The log sink must use HTTPS.")
        self.url = url
        self._token = token
        self._timeout = timeout_seconds
        self._queue: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=capacity)
        self._thread = threading.Thread(target=self._run, name="log-sink", daemon=True)
        self._thread.start()
        self.setFormatter(formatter)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            payload = json.loads(self.format(record))
            self._queue.put_nowait(_redact(payload))
        except Exception:  # noqa: BLE001
            self.handleError(record)

    def _run(self) -> None:
        while True:
            batch: list[dict[str, Any]] = []
            item = self._queue.get()
            if item is None:
                return
            batch.append(item)
            while len(batch) < 100:
                try:
                    item = self._queue.get_nowait()
                except queue.Empty:
                    break
                if item is None:
                    break
                batch.append(item)
            body = json.dumps({"records": batch}, default=str).encode()
            headers = {"Content-Type": "application/json"}
            if self._token:
                headers["Authorization"] = f"Bearer {self._token}"
            try:
                request = urllib.request.Request(
                    self.url, data=body, headers=headers, method="POST"
                )
                urllib.request.urlopen(request, timeout=self._timeout).read(1024)
            except Exception:  # noqa: BLE001
                # A broken sink must never take down the application.
                pass

    def close(self) -> None:
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        super().close()


class ConsoleFormatter(logging.Formatter):
    def __init__(self, *, service: str) -> None:
        super().__init__(
            fmt="%(asctime)s %(levelname)-8s [%(request_id)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S%z",
        )
        self._service = service

    def format(self, record: logging.LogRecord) -> str:
        if not getattr(record, "request_id", None):
            record.request_id = "-"
        return redact_text(super().format(record))


def configure_logging(settings: Settings) -> None:
    """Install a single stdout handler with structured output."""
    handler = logging.StreamHandler(sys.stdout)
    if settings.log_format == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(ConsoleFormatter(service=settings.app_name))
    handler.addFilter(_ContextFilter(service=settings.app_name, environment=settings.environment))

    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
    root.addHandler(handler)
    if settings.log_sink_url:
        sink_formatter = JsonFormatter()
        sink = HttpLogSinkHandler(
            url=settings.log_sink_url,
            token=settings.log_sink_token.get_secret_value() if settings.log_sink_token else None,
            timeout_seconds=settings.log_sink_timeout_seconds,
            formatter=sink_formatter,
        )
        sink.addFilter(_ContextFilter(service=settings.app_name, environment=settings.environment))
        root.addHandler(sink)
    root.setLevel(settings.log_level)

    for noisy in ("uvicorn", "uvicorn.error", "uvicorn.access", "sqlalchemy.engine"):
        logger = logging.getLogger(noisy)
        logger.handlers = []
        logger.propagate = True
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("sqlalchemy.engine").setLevel(
        logging.INFO if settings.db_echo else logging.WARNING
    )
