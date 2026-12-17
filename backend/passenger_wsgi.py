"""cPanel Passenger entrypoint.

cPanel's Python application runner is WSGI, so the ASGI app is wrapped with
``a2wsgi``. ``LifespanASGIMiddleware`` also runs FastAPI startup/shutdown once
per process. Install ``requirements.txt`` (which includes ``a2wsgi``) on the
host.
"""

from __future__ import annotations

from app.cpanel import LifespanASGIMiddleware
from app.main import app as asgi_app

application = LifespanASGIMiddleware(asgi_app, wait_time=30)
