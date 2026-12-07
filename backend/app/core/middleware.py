"""HTTP middleware: request correlation, access logs and security headers."""

from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import bind_request_id, clear_request_id
from app.core.metrics import METRICS

logger = logging.getLogger(__name__)

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


def apply_security_headers(response: Response, *, hsts: bool) -> None:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if hsts:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )


class RequestContextMiddleware:
    """Pure ASGI request correlation.

    Being a pure ASGI middleware (rather than ``BaseHTTPMiddleware``) keeps the
    context variable in the same task as Starlette's server-error handler, so
    even unhandled 500 responses can report the request id.
    """

    def __init__(self, app: ASGIApp, *, header_name: str = "X-Request-ID") -> None:
        self.app = app
        self._header_name = header_name

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get(self._header_name)
        request_id = (
            incoming if incoming and _REQUEST_ID_PATTERN.match(incoming) else uuid.uuid4().hex
        )
        bind_request_id(request_id)
        scope.setdefault("state", {})["request_id"] = request_id

        started = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                MutableHeaders(scope=message).setdefault(self._header_name, request_id)
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            # The outer server-error handler runs in this same task and reads
            # the request id from context, so it is cleared only after success.
            raise
        finally:
            duration = time.perf_counter() - started
            route = scope.get("route")
            path = getattr(route, "path", None) or scope.get("path") or "unknown"
            METRICS.increment(
                "humisense_http_requests_total",
                {
                    "method": str(scope.get("method") or "UNKNOWN"),
                    "route": str(path)[:120],
                    "status": str(status_code),
                },
            )
            METRICS.observe(
                "humisense_http_request_duration_seconds",
                duration,
                {
                    "method": str(scope.get("method") or "UNKNOWN"),
                    "route": str(path)[:120],
                },
            )
            logger.info(
                "http_request",
                extra={
                    "event": "http_request",
                    "method": scope.get("method"),
                    "path": scope.get("path"),
                    "status_code": status_code,
                    "duration_ms": round(duration * 1000, 2),
                    "client_ip": scope.get("client", (None, None))[0],
                },
            )
            if status_code < 500:
                clear_request_id()


class SecurityHeadersMiddleware:
    """Baseline hardening headers for every non-error response."""

    def __init__(self, app: ASGIApp, *, hsts: bool = False) -> None:
        self.app = app
        self._hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(
                    {
                        "X-Content-Type-Options": "nosniff",
                        "X-Frame-Options": "DENY",
                        "Referrer-Policy": "no-referrer",
                        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
                        **(
                            {"Strict-Transport-Security": "max-age=31536000; includeSubDomains"}
                            if self._hsts
                            else {}
                        ),
                    }
                )
            await send(message)

        await self.app(scope, receive, send_wrapper)
