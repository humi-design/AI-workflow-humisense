"""cPanel Passenger entrypoint.

cPanel's Python application runner is WSGI, so the ASGI app is wrapped with
``a2wsgi``. Install the ``cpanel`` extra (``pip install a2wsgi``) on the host.
"""

from __future__ import annotations

from a2wsgi import ASGIMiddleware

from app.main import app as asgi_app

application = ASGIMiddleware(asgi_app)
