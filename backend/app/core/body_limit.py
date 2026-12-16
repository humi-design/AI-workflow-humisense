"""Global request-body limit.

Per-endpoint upload checks remain in place for product-specific limits. This
middleware is the last line of defence against oversized JSON, form and
chunked bodies that would otherwise be buffered before an endpoint can reject
them.
"""

from __future__ import annotations

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_payload


class RequestBodyLimitMiddleware:
    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        declared = headers.get("content-length")
        chunked = bool(headers.get("transfer-encoding"))
        if declared is not None:
            try:
                declared_bytes = int(declared)
            except ValueError:
                declared_bytes = -1
            if declared_bytes < 0:
                response = JSONResponse(
                    status_code=400,
                    content=error_payload(
                        code="bad_request",
                        message="The Content-Length header is invalid.",
                    ),
                )
                await response(scope, receive, send)
                return
            if declared_bytes > self.max_bytes:
                response = JSONResponse(
                    status_code=413,
                    content=error_payload(
                        code="payload_too_large",
                        message=f"The request exceeds the {self.max_bytes} byte limit.",
                    ),
                )
                await response(scope, receive, send)
                return

        if (
            declared is not None and not chunked
        ) or scope["method"] in {"GET", "HEAD", "OPTIONS"}:
            await self.app(scope, receive, send)
            return

        # Chunked requests have no declared size, so buffer them here before the
        # router can consume them. FastAPI converts exceptions raised from a
        # request stream into a generic 400, which would hide the 413.
        chunks: list[bytes] = []
        received = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                response = JSONResponse(
                    status_code=400,
                    content=error_payload(
                        code="bad_request",
                        message="The request body could not be read.",
                    ),
                )
                await response(scope, receive, send)
                return
            if message["type"] != "http.request":
                continue
            body = message.get("body", b"")
            received += len(body)
            if received > self.max_bytes:
                response = JSONResponse(
                    status_code=413,
                    content=error_payload(
                        code="payload_too_large",
                        message=f"The request exceeds the {self.max_bytes} byte limit.",
                    ),
                )
                await response(scope, receive, send)
                return
            chunks.append(body)
            if not message.get("more_body", False):
                break

        buffered = b"".join(chunks)
        replayed = False

        async def replay_receive() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": buffered, "more_body": False}
            return await receive()

        await self.app(scope, replay_receive, send)
