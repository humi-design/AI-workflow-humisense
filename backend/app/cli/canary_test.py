"""Safe, read-only Canary connection verification.

Usage:
    python -m app.cli.canary_test --connection <connector-id>

The command loads an existing organization-scoped Canary connector, performs
DNS/TLS/authentication checks and bounded discovery/read probes, and prints a
sanitized JSON report. It never prints credentials and never starts an
unbounded historical backfill.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import socket
import ssl
import sys
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from app.connectors.base import ConnectorContext, build_context
from app.connectors.canary_connector import CanaryConnector
from app.connectors.config import CanaryConnectorConfig
from app.connectors.transport import validate_outbound_url
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.database.session import Database
from app.repositories.integration import ConnectorRepository
from app.security.credentials import CredentialCipher


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): _sanitize(item)
            for key, item in value.items()
            if str(key).lower()
            not in {"password", "token", "user_token", "accesstoken", "api_token", "authorization"}
        }
    if isinstance(value, list):
        return [_sanitize(item) for item in value[:20]]
    if isinstance(value, (datetime,)):
        return value.isoformat()
    return value


async def _tls_check(host: str, port: int, timeout_seconds: float = 10.0) -> dict[str, Any]:
    def handshake() -> dict[str, Any]:
        context = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=timeout_seconds) as raw:
            with context.wrap_socket(raw, server_hostname=host) as tls:
                cert = tls.getpeercert() or {}
                return {
                    "ok": True,
                    "tls_version": tls.version(),
                    "subject": cert.get("subject"),
                    "issuer": cert.get("issuer"),
                    "not_after": cert.get("notAfter"),
                }

    try:
        return await asyncio.to_thread(handshake)
    except Exception as exc:  # noqa: BLE001 - diagnostic report
        return {"ok": False, "error": type(exc).__name__}


async def verify(connector_id: str, settings: Settings) -> dict[str, Any]:
    database = Database(
        settings.database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle_seconds=settings.db_pool_recycle_seconds,
        connect_timeout_seconds=settings.db_connect_timeout_seconds,
    )
    report: dict[str, Any] = {
        "connector_id": connector_id,
        "checked_at": datetime.now(UTC).isoformat(),
        "read_only": True,
    }
    try:
        async with database.session_factory()() as session:
            connector = await ConnectorRepository(session).get_by_id_global(connector_id)
            if connector is None:
                return {**report, "status": "not_found", "error": "Connector was not found."}
            if connector.connector_type.value != "canary":
                return {**report, "status": "wrong_type", "error": "Connector is not Canary."}
            report.update(
                {
                    "organization_id": connector.organization_id,
                    "connector_name": connector.name,
                    "enabled": connector.is_active,
                }
            )
            config = CanaryConnectorConfig.model_validate(connector.config)
            if not config.base_url:
                return {
                    **report,
                    "status": "configuration_required",
                    "error": "base_url is missing.",
                }
            parsed = urlparse(config.base_url)
            host = parsed.hostname or ""
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
            report["endpoint"] = {
                "scheme": parsed.scheme,
                "host": host,
                "port": port,
                "path": parsed.path,
            }
            try:
                target = await validate_outbound_url(
                    config.base_url,
                    allow_private=settings.connector_allow_private_networks,
                    require_https=not settings.connector_allow_insecure_http,
                )
                report["network"] = {
                    "dns": "ok",
                    "resolved_address": target.address,
                    "https_required": not settings.connector_allow_insecure_http,
                }
            except AppError as exc:
                return {**report, "status": "network_blocked", "error": exc.message}
            report["tls"] = (
                await _tls_check(host, port)
                if parsed.scheme == "https"
                else {"ok": False, "error": "HTTPS is not configured"}
            )
            cipher = CredentialCipher.from_settings(settings)
            credentials: dict[str, str] = {}
            if connector.credentials_encrypted:
                credentials.update(cipher.decrypt_json(connector.credentials_encrypted))
            context = build_context(
                organization_id=connector.organization_id,
                connector_id=connector.id,
                config=connector.config,
                credentials=credentials,
                allow_private_networks=settings.connector_allow_private_networks,
                allow_insecure_http=settings.connector_allow_insecure_http,
            )
            adapter = CanaryConnector()
            auth = await adapter.authenticate(context)
            report["authentication"] = {"ok": auth.authenticated, "detail": auth.detail}
            if not auth.authenticated:
                return {**report, "status": "authentication_failed"}
            try:
                views = await adapter.get_views(context)
                nodes = await adapter.browse_nodes(context, config.path)
                tags = await adapter.browse_tags(context, limit=10)
                properties = await adapter.get_tag_properties(context, tags[:5])
                report["discovery"] = {
                    "views": views[:20],
                    "nodes": list(nodes.keys())[:20],
                    "sample_tags": tags[:10],
                    "tag_properties": _sanitize(properties),
                }
            except AppError as exc:
                report["discovery"] = {"error": exc.message}
                tags = []
            if tags or config.tags:
                selected = (tags or config.tags)[:5]
                latest_context = _context_with_config(context, {"tags": selected})
                latest = await adapter.fetch(latest_context)
                report["latest_reading"] = {
                    "tag_count": len(latest.records),
                    "records": [
                        {
                            "tag": record.payload.get("tag"),
                            "occurred_at": record.occurred_at.isoformat()
                            if record.occurred_at
                            else None,
                            "latest": (record.payload.get("values") or [None])[-1],
                        }
                        for record in latest.records[:5]
                    ],
                }
                end = datetime.now(UTC)
                start = end - timedelta(minutes=15)
                history_context = _context_with_config(
                    context,
                    {
                        "tags": selected,
                        "start_time": start.isoformat(),
                        "end_time": end.isoformat(),
                        "max_size": 20,
                    },
                )
                history = await adapter.fetch(history_context)
                report["bounded_history"] = {
                    "window_minutes": 15,
                    "max_size": 20,
                    "tag_count": len(history.records),
                    "point_count": sum(
                        len(record.payload.get("values") or []) for record in history.records
                    ),
                }
            report["status"] = "ok"
            return _sanitize(report)
    finally:
        await database.dispose()


def _context_with_config(context: ConnectorContext, overrides: dict[str, Any]) -> ConnectorContext:
    config = dict(context.config)
    config.update(overrides)
    return context.model_copy(update={"config": config})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify a Canary connection safely")
    parser.add_argument("--connection", required=True, help="Connector id")
    parser.add_argument("--json", action="store_true", help="Emit JSON only")
    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(settings)
    try:
        report = asyncio.run(verify(args.connection, settings))
    except Exception as exc:  # noqa: BLE001 - operator diagnostic
        report = {
            "status": "error",
            "connector_id": args.connection,
            "error": type(exc).__name__,
        }
    print(json.dumps(report, indent=2, default=str))
    return 0 if report.get("status") == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
