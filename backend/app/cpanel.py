"""cPanel Passenger compatibility helpers.

Passenger speaks WSGI, while FastAPI is ASGI. ``a2wsgi`` bridges one request at
a time, but its default middleware does not send ASGI lifespan events. This
wrapper runs the FastAPI lifespan startup once before the first request and
requests shutdown at process exit so database pools are created and disposed on
the same event loop that serves requests.

WebSockets are not carried over WSGI. Humisense declares no WebSocket routes;
a future real-time surface needs an ASGI host rather than Passenger.
"""

from __future__ import annotations

import asyncio
import atexit
import threading
from typing import Any

from a2wsgi import ASGIMiddleware


class LifespanASGIMiddleware(ASGIMiddleware):
    def __init__(
        self,
        app: Any,
        wait_time: float | None = None,
        *,
        startup_timeout_seconds: float = 30.0,
    ) -> None:
        super().__init__(app, wait_time=wait_time)
        self._startup_timeout_seconds = startup_timeout_seconds
        self._startup_lock = threading.Lock()
        self._startup_complete = threading.Event()
        self._startup_error: BaseException | None = None
        self._shutdown_requested = threading.Event()
        self._shutdown_complete = threading.Event()
        self._closed = False
        atexit.register(self.close)

    def __call__(self, environ: dict[str, Any], start_response: Any) -> Any:
        self._ensure_startup()
        return super().__call__(environ, start_response)

    def _ensure_startup(self) -> None:
        if self._startup_complete.is_set():
            return
        with self._startup_lock:
            if self._startup_complete.is_set():
                return
            loop = self.loop
            asyncio.run_coroutine_threadsafe(self._run_lifespan(), loop)
            if not self._startup_complete.wait(self._startup_timeout_seconds):
                raise RuntimeError("The application lifespan startup timed out.")
            if self._startup_error is not None:
                raise RuntimeError("The application lifespan startup failed.") from (
                    self._startup_error
                )

    async def _run_lifespan(self) -> None:
        startup_sent = False

        async def receive() -> dict[str, str]:
            nonlocal startup_sent
            if not startup_sent:
                startup_sent = True
                return {"type": "lifespan.startup"}
            await asyncio.to_thread(self._shutdown_requested.wait)
            return {"type": "lifespan.shutdown"}

        async def send(message: dict[str, str]) -> None:
            if message["type"] == "lifespan.startup.complete":
                self._startup_complete.set()
            elif message["type"] == "lifespan.startup.failed":
                self._startup_error = RuntimeError(message.get("message", "startup failed"))
                self._startup_complete.set()
            elif message["type"] == "lifespan.shutdown.complete":
                self._shutdown_complete.set()

        try:
            await self.app(
                {"type": "lifespan", "asgi": {"version": "3.0", "spec_version": "2.0"}},
                receive,
                send,
            )
        except BaseException as exc:  # noqa: BLE001 - propagated to the first request
            if not self._startup_complete.is_set():
                self._startup_error = exc
                self._startup_complete.set()
            else:
                self._shutdown_complete.set()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if not self._startup_complete.is_set():
            return
        self._shutdown_requested.set()
        self._shutdown_complete.wait(10)
