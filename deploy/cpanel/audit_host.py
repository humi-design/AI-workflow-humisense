#!/usr/bin/env python3
"""Audit a cPanel account before deploying Humisense.

Run this on the target host with the same interpreter that will run the
Passenger application:

    /home/USER/virtualenv/api.example.com/3.11/bin/python \
        deploy/cpanel/audit_host.py --domain api.example.com \
        --public-html /home/USER/public_html --json-out host-audit.json

The script never prints secret values. It reports what it can prove from the
shell; cPanel UI-only settings (Python application creation, AutoSSL and cron
entries) must still be confirmed manually.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import re
import shutil
import socket
import ssl
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[2] / "backend"
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
PASS = "pass"
WARN = "warn"
FAIL = "fail"
SKIP = "skipped"


@dataclass
class Check:
    key: str
    label: str
    status: str
    detail: str
    remediation: str = ""


class Audit:
    def __init__(self) -> None:
        self.checks: list[Check] = []
        self.settings: Any = None

    def add(
        self,
        key: str,
        label: str,
        status: str,
        detail: str,
        remediation: str = "",
    ) -> None:
        self.checks.append(Check(key, label, status, detail, remediation))

    def has_failures(self) -> bool:
        return any(check.status == FAIL for check in self.checks)

    def counts(self) -> dict[str, int]:
        return {
            status: sum(1 for check in self.checks if check.status == status)
            for status in (PASS, WARN, FAIL, SKIP)
        }


def _run(command: list[str], *, timeout: float = 10.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def check_host(audit: Audit) -> None:
    version_file = Path("/usr/local/cpanel/version")
    if version_file.is_file():
        version = version_file.read_text(encoding="utf-8", errors="replace").strip()
        audit.add("cpanel", "cPanel detected", PASS, f"cPanel {version}")
    else:
        audit.add(
            "cpanel",
            "cPanel detected",
            WARN,
            "No /usr/local/cpanel/version file. This is not a cPanel host or the shell is isolated.",
            "Run the audit through the cPanel account shell, not a local workstation.",
        )

    audit.add(
        "os",
        "Operating system",
        PASS,
        f"{platform.platform()} ({platform.machine()})",
    )
    audit.add(
        "python",
        "Python runtime",
        PASS if sys.version_info >= (3, 11) else FAIL,
        f"{sys.version} at {sys.executable}",
        "Select Python 3.11 or newer in cPanel Setup Python App.",
    )

    versions: list[str] = []
    for candidate in (
        Path("/opt/cpanel/ea-python/versions"),
        Path("/usr/local/bin"),
        Path("/usr/bin"),
    ):
        if candidate.is_dir():
            for item in candidate.glob("python3.*"):
                versions.append(str(item))
    if versions:
        audit.add("python_versions", "Available Python versions", PASS, ", ".join(sorted(set(versions))))
    else:
        audit.add(
            "python_versions",
            "Available Python versions",
            WARN,
            "No versioned Python executables found in the common cPanel paths.",
            "Confirm available versions in cPanel Setup Python App.",
        )


def check_passenger(audit: Audit) -> None:
    entrypoint = BACKEND_ROOT / "passenger_wsgi.py"
    audit.add(
        "passenger_entrypoint",
        "Passenger entrypoint",
        PASS if entrypoint.is_file() else FAIL,
        str(entrypoint) if entrypoint.is_file() else "backend/passenger_wsgi.py is missing",
        "Deploy backend/passenger_wsgi.py and set it as the startup file.",
    )

    if importlib.util.find_spec("a2wsgi") is None:
        audit.add(
            "asgi_adapter",
            "ASGI-to-WSGI adapter",
            FAIL,
            "a2wsgi is not installed in this interpreter.",
            "Install requirements.txt in the cPanel virtualenv; a2wsgi is included.",
        )
    else:
        audit.add("asgi_adapter", "ASGI-to-WSGI adapter", PASS, "a2wsgi is importable.")

    tmp = BACKEND_ROOT / "tmp"
    writable = tmp.is_dir() and os.access(tmp, os.W_OK)
    audit.add(
        "passenger_restart",
        "Passenger restart path",
        PASS if writable else WARN,
        f"{tmp} is writable" if writable else f"{tmp} is missing or not writable",
        "Create backend/tmp and touch tmp/restart.txt after each release.",
    )

    passenger_env = {
        key: os.environ.get(key)
        for key in ("PASSENGER_APP_ENV", "PASSENGER_BASE_URI", "PASSENGER_APP_ROOT")
        if os.environ.get(key)
    }
    audit.add(
        "passenger_environment",
        "Passenger runtime environment",
        PASS if passenger_env else WARN,
        json.dumps(passenger_env) if passenger_env else "Not running under Passenger in this shell.",
        "Create the Python application in cPanel and verify its startup file and application root.",
    )

    try:
        source = entrypoint.read_text(encoding="utf-8")
    except OSError:
        source = ""
    if "LifespanASGIMiddleware" in source or "ASGIMiddleware" in source:
        audit.add(
            "passenger_asgi_wrapper",
            "FastAPI ASGI wrapping",
            PASS,
            "passenger_wsgi.py wraps the ASGI app with a2wsgi.",
        )
    else:
        audit.add(
            "passenger_asgi_wrapper",
            "FastAPI ASGI wrapping",
            FAIL,
            "passenger_wsgi.py does not wrap the ASGI app.",
            "Use app.cpanel.LifespanASGIMiddleware around app.main:app.",
        )

    if importlib.util.find_spec("app.main") is None:
        audit.add(
            "app_import",
            "Application import",
            FAIL,
            "The app package is not importable from this interpreter.",
            "Run from backend/ or install the application package in the virtualenv.",
        )
    else:
        audit.add("app_import", "Application import", PASS, "app.main is importable.")


def check_settings(audit: Audit) -> None:
    try:
        from app.core.config import Settings

        settings = Settings()
    except Exception as exc:
        audit.add(
            "settings",
            "Production settings",
            FAIL,
            f"Settings failed validation: {type(exc).__name__}: {exc}",
            "Create backend/.env from .env.example with production values.",
        )
        return

    audit.settings = settings
    audit.add(
        "settings_environment",
        "Environment",
        PASS if settings.is_production else WARN,
        settings.environment,
        "Set ENVIRONMENT=production on the cPanel application.",
    )
    audit.add(
        "settings_database",
        "Database URL",
        PASS,
        settings.database_url_safe,
    )
    audit.add(
        "settings_docs",
        "API docs",
        PASS if not settings.enable_docs else WARN,
        "disabled" if not settings.enable_docs else "enabled",
        "Set ENABLE_DOCS=false in production.",
    )
    audit.add(
        "settings_cookies",
        "Secure cookies",
        PASS if settings.cookie_secure else FAIL,
        "enabled" if settings.cookie_secure else "disabled",
        "Set COOKIE_SECURE=true.",
    )
    audit.add(
        "settings_cors",
        "CORS origins",
        PASS if settings.cors_origins and "*" not in settings.cors_origins else FAIL,
        ", ".join(settings.cors_origins) if settings.cors_origins else "none",
        "Set exact frontend origins; wildcards are rejected in production.",
    )
    audit.add(
        "settings_hosts",
        "Allowed hosts",
        PASS if settings.allowed_hosts else FAIL,
        ", ".join(settings.allowed_hosts),
        "Set the exact API hostname in ALLOWED_HOSTS.",
    )
    audit.add(
        "settings_logging",
        "Logging",
        PASS if settings.log_format == "json" else WARN,
        f"level={settings.log_level} format={settings.log_format}",
        "Use LOG_FORMAT=json and LOG_LEVEL=INFO in production.",
    )
    audit.add(
        "settings_email",
        "Email transport",
        PASS if settings.email_transport == "smtp" else WARN,
        f"{settings.email_transport} via {settings.smtp_host or 'not configured'}",
        "Set EMAIL_TRANSPORT=smtp and real SMTP credentials for invitations and password reset.",
    )
    if settings.trust_forwarded_headers:
        audit.add(
            "settings_proxy",
            "Forwarded headers",
            PASS if settings.trusted_proxy_ips else FAIL,
            "enabled" if settings.trusted_proxy_ips else "enabled without trusted proxy IPs",
            "Set TRUSTED_PROXY_IPS to the cPanel/Apache proxy addresses.",
        )
    else:
        audit.add(
            "settings_proxy",
            "Forwarded headers",
            PASS,
            "disabled (direct client address is used)",
        )
    audit.add(
        "settings_webauthn",
        "WebAuthn origin",
        PASS if settings.webauthn_rp_id and settings.webauthn_origin else WARN,
        f"rp_id={settings.webauthn_rp_id} origin={settings.webauthn_origin or 'unset'}",
        "Set WEBAUTHN_RP_ID and WEBAUTHN_ORIGIN to the frontend hostname.",
    )


def check_mysql(audit: Audit, *, skip: bool) -> None:
    if skip:
        audit.add("mysql", "MySQL", SKIP, "Database checks skipped by request.")
        return
    settings = audit.settings
    if settings is None:
        audit.add(
            "mysql",
            "MySQL",
            FAIL,
            "No valid settings, so the database cannot be checked.",
            "Fix the production environment first.",
        )
        return
    try:
        import pymysql
        from sqlalchemy.engine import make_url

        url = make_url(settings.database_url)
        connection = pymysql.connect(
            host=url.host or "localhost",
            port=url.port or 3306,
            user=url.username,
            password=url.password,
            database=url.database,
            charset="utf8mb4",
            connect_timeout=5,
            read_timeout=10,
            write_timeout=10,
            cursorclass=pymysql.cursors.DictCursor,
        )
    except Exception as exc:
        audit.add(
            "mysql",
            "MySQL connection",
            FAIL,
            f"{type(exc).__name__}: {exc}",
            "Check the cPanel database prefix, user grant, password encoding and localhost hostname.",
        )
        return

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT VERSION() AS version, @@version_comment AS comment")
            version = cursor.fetchone() or {}
            value = str(version.get("version", "unknown"))
            comment = str(version.get("comment", ""))
            is_mysql8 = value.startswith("8.")
            audit.add(
                "mysql_version",
                "MySQL version",
                PASS if is_mysql8 else WARN,
                f"{value} ({comment})",
                "MySQL 8 is the supported target; MariaDB is not covered by the verified deployment.",
            )

            cursor.execute(
                "SELECT DEFAULT_CHARACTER_SET_NAME AS charset, "
                "DEFAULT_COLLATION_NAME AS collation "
                "FROM information_schema.SCHEMATA WHERE SCHEMA_NAME = DATABASE()"
            )
            schema = cursor.fetchone() or {}
            charset = str(schema.get("charset", "unknown"))
            collation = str(schema.get("collation", "unknown"))
            audit.add(
                "mysql_charset",
                "Database charset",
                PASS if charset == "utf8mb4" else WARN,
                f"{charset}/{collation}",
                "Create the database with utf8mb4 and utf8mb4_0900_ai_ci.",
            )

            cursor.execute("SELECT @@sql_mode AS mode")
            mode = str((cursor.fetchone() or {}).get("mode", ""))
            audit.add(
                "mysql_sql_mode",
                "SQL mode",
                PASS if "STRICT_TRANS_TABLES" in mode else WARN,
                mode or "empty",
                "Keep MySQL strict mode enabled.",
            )

            cursor.execute("SELECT CURRENT_USER() AS user")
            current_user = str((cursor.fetchone() or {}).get("user", "unknown"))
            cursor.execute("SHOW GRANTS")
            grants = "\n".join(
                str(next(iter(row.values())))
                for row in cursor.fetchall()
                if row
            )
            required = ["SELECT", "INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "INDEX", "REFERENCES"]
            missing = [
                privilege
                for privilege in required
                if privilege not in grants.upper() and "ALL PRIVILEGES" not in grants.upper()
            ]
            audit.add(
                "mysql_grants",
                "Database grants",
                PASS if not missing else FAIL,
                f"user={current_user}; missing={', '.join(missing) if missing else 'none'}",
                "Grant the application user SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX and REFERENCES on its own database only.",
            )
            if "ON *.*" in grants.upper() and "ALL PRIVILEGES" in grants.upper():
                audit.add(
                    "mysql_overprivileged",
                    "Database least privilege",
                    WARN,
                    "The application user has global ALL PRIVILEGES.",
                    "Use a database-scoped cPanel user; do not use the cPanel account superuser.",
                )
            else:
                audit.add("mysql_overprivileged", "Database least privilege", PASS, "No global ALL PRIVILEGES observed.")

            cursor.execute("SHOW TABLES LIKE 'alembic_version'")
            has_alembic = cursor.fetchone() is not None
            if has_alembic:
                cursor.execute("SELECT version_num FROM alembic_version")
                row = cursor.fetchone() or {}
                audit.add(
                    "alembic",
                    "Alembic version",
                    PASS,
                    str(row.get("version_num", "unknown")),
                )
            else:
                audit.add(
                    "alembic",
                    "Alembic version",
                    WARN,
                    "alembic_version table is absent; migrations have not been applied.",
                    "Run alembic upgrade head before starting Passenger.",
                )
    except Exception as exc:
        audit.add(
            "mysql_query",
            "MySQL metadata",
            FAIL,
            f"{type(exc).__name__}: {exc}",
            "Check the database user's privileges and the server version.",
        )
    finally:
        connection.close()


def check_static(audit: Audit, *, public_html: Path | None) -> None:
    dist = REPO_ROOT / "frontend" / "dist"
    if dist.is_dir():
        index = dist / "index.html"
        audit.add(
            "frontend_build",
            "Frontend build",
            PASS if index.is_file() else FAIL,
            str(dist) if index.is_file() else f"{dist} has no index.html",
            "Run npm run build with the production VITE_API_BASE_URL.",
        )
        audit.add(
            "frontend_no_env",
            "Frontend secret hygiene",
            PASS if not any(dist.rglob(".env*")) else FAIL,
            "no .env files in dist" if not any(dist.rglob(".env*")) else "environment files found in dist",
            "Never copy .env or node_modules into the web root.",
        )
    else:
        audit.add(
            "frontend_build",
            "Frontend build",
            WARN,
            f"{dist} is absent.",
            "Build the frontend on a build machine and upload dist contents.",
        )

    if public_html is None:
        audit.add(
            "public_html",
            "Static document root",
            SKIP,
            "No --public-html path supplied.",
            "Re-run with --public-html /home/USER/public_html.",
        )
        return
    index = public_html / "index.html"
    htaccess = public_html / ".htaccess"
    audit.add(
        "public_html_index",
        "Static index",
        PASS if index.is_file() else FAIL,
        str(index),
        "Upload the contents of frontend/dist, not the dist directory itself.",
    )
    audit.add(
        "public_html_htaccess",
        "SPA routing",
        PASS if htaccess.is_file() else FAIL,
        str(htaccess),
        "Install deploy/cpanel/public_html.htaccess so client-side routes fall back to index.html.",
    )
    if htaccess.is_file():
        rules = htaccess.read_text(encoding="utf-8", errors="replace")
        audit.add(
            "public_html_api_exclusion",
            "API route exclusion",
            PASS if "!^/api/" in rules else WARN,
            "found" if "!^/api/" in rules else "not found",
            "Exclude /api from the SPA rewrite when the API shares the frontend domain.",
        )
    exposed = [
        name
        for name in ("app", "backend", "passenger_wsgi.py", ".env", "alembic.ini")
        if (public_html / name).exists()
    ]
    audit.add(
        "public_html_secrets",
        "Web-root secret exposure",
        PASS if not exposed else FAIL,
        "none" if not exposed else ", ".join(exposed),
        "Keep the backend outside public_html; only frontend/dist belongs in the web root.",
    )


def check_cron(audit: Audit) -> None:
    crontab = shutil.which("crontab")
    if not crontab:
        audit.add(
            "cron",
            "Cron availability",
            FAIL,
            "crontab is not on PATH.",
            "Use cPanel Cron Jobs or ask the host to enable cron.",
        )
        return
    try:
        result = _run([crontab, "-l"])
    except Exception as exc:
        audit.add("cron", "Cron availability", WARN, f"crontab failed: {exc}")
        return
    if result.returncode != 0:
        audit.add(
            "cron",
            "Cron availability",
            WARN,
            "No crontab is installed for this account.",
            "Add the Layer 16 cron entries in cPanel Cron Jobs.",
        )
        return
    lines = [line for line in result.stdout.splitlines() if line.strip() and not line.startswith("#")]
    task_lines = [line for line in lines if "app.tasks.cli" in line]
    audit.add(
        "cron",
        "Cron availability",
        PASS,
        f"{len(lines)} entries; {len(task_lines)} Humisense task entries",
    )
    if not task_lines:
        audit.add(
            "cron_tasks",
            "Scheduled tasks",
            WARN,
            "No app.tasks.cli entries found.",
            "Install deploy/cpanel/cron.example after replacing the path placeholders.",
        )
    else:
        audit.add("cron_tasks", "Scheduled tasks", PASS, "Humisense task entries are installed.")
    if shutil.which("flock"):
        audit.add("flock", "Cron overlap guard", PASS, "flock is available.")
    else:
        audit.add(
            "flock",
            "Cron overlap guard",
            WARN,
            "flock is not available; the database GET_LOCK guard still prevents overlap.",
        )
    for tool in ("mysqldump", "mysql", "tar", "gzip"):
        audit.add(
            f"tool_{tool}",
            f"{tool} availability",
            PASS if shutil.which(tool) else WARN,
            shutil.which(tool) or "not found",
            f"Install or locate {tool} for backup and restore operations.",
        )


def _tls_probe(host: str, port: int, timeout: float) -> dict[str, Any]:
    context = ssl.create_default_context()
    with socket.create_connection((host, port), timeout=timeout) as raw:
        with context.wrap_socket(raw, server_hostname=host) as tls:
            cert = tls.getpeercert()
            return {
                "host": host,
                "port": port,
                "tls_version": tls.version(),
                "cipher": tls.cipher()[0] if tls.cipher() else None,
                "not_after": cert.get("notAfter"),
                "issuer": cert.get("issuer"),
            }


def check_network(audit: Audit, *, skip: bool, timeout: float, canary_host: str | None) -> None:
    if skip:
        audit.add("network", "Outbound internet", SKIP, "Network checks skipped by request.")
        return
    hosts = [
        "api.openai.com",
        "api.anthropic.com",
        "api.groq.com",
        "generativelanguage.googleapis.com",
    ]
    if canary_host:
        hosts.append(canary_host)
    for host in hosts:
        try:
            result = _tls_probe(host, 443, timeout)
            audit.add(
                f"outbound_{host}",
                f"Outbound TLS: {host}",
                PASS,
                f"{result['tls_version']} certificate expires {result['not_after']}",
            )
        except Exception as exc:
            audit.add(
                f"outbound_{host}",
                f"Outbound TLS: {host}",
                FAIL,
                f"{type(exc).__name__}: {exc}",
                "Allow outbound TCP 443 from the account; verify DNS and firewall policy with the host.",
            )


def check_ssl(audit: Audit, *, domain: str | None, timeout: float) -> None:
    if not domain:
        audit.add(
            "ssl",
            "TLS certificate",
            SKIP,
            "No --domain supplied.",
            "Re-run with the public API or frontend hostname.",
        )
        return
    try:
        result = _tls_probe(domain, 443, timeout)
    except Exception as exc:
        audit.add(
            "ssl",
            "TLS certificate",
            FAIL,
            f"{domain}: {type(exc).__name__}: {exc}",
            "Run AutoSSL and verify the domain resolves to this cPanel account.",
        )
        return
    not_after = result.get("not_after")
    days_left: int | None = None
    if not_after:
        try:
            expires = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=UTC)
            days_left = (expires - datetime.now(UTC)).days
        except ValueError:
            pass
    status = PASS if days_left is None or days_left >= 14 else WARN
    audit.add(
        "ssl",
        "TLS certificate",
        status,
        f"{domain}: {result['tls_version']}; expires {not_after}; days_left={days_left}",
        "Renew the certificate in cPanel AutoSSL before it expires.",
    )


def check_websocket(audit: Audit) -> None:
    try:
        from app.main import app

        websocket_routes = [
            route
            for route in app.routes
            if route.__class__.__name__ == "WebSocketRoute"
        ]
    except Exception as exc:
        audit.add(
            "websocket",
            "WebSocket support",
            WARN,
            f"Could not inspect application routes: {type(exc).__name__}",
            "Confirm whether any feature requires WebSockets.",
        )
        return
    if websocket_routes:
        audit.add(
            "websocket",
            "WebSocket support",
            FAIL,
            f"{len(websocket_routes)} WebSocket route(s) declared, but Passenger WSGI cannot carry WebSockets.",
            "Deploy the API on an ASGI host (VPS/container) or remove the WebSocket dependency.",
        )
    else:
        audit.add(
            "websocket",
            "WebSocket support",
            PASS,
            "The application declares no WebSocket routes; Passenger WSGI is sufficient.",
        )


def _cgroup_memory_limit() -> int | None:
    candidates = (
        Path("/sys/fs/cgroup/memory.max"),
        Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"),
    )
    for path in candidates:
        try:
            raw = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if raw and raw != "max" and raw.isdigit():
            value = int(raw)
            if value < 1 << 60:
                return value
    return None


def check_resources(audit: Audit) -> None:
    cpu_count = os.cpu_count() or 1
    audit.add(
        "cpu",
        "CPU",
        PASS if cpu_count >= 2 else WARN,
        f"{cpu_count} logical CPU(s)",
        "Shared cPanel plans may have one CPU; keep ML and connector batches small.",
    )
    memory = _cgroup_memory_limit()
    if memory is None:
        try:
            memory = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        except (AttributeError, ValueError, OSError):
            memory = None
    if memory:
        gib = memory / (1024**3)
        audit.add(
            "memory",
            "Memory limit",
            PASS if gib >= 2 else WARN,
            f"{gib:.1f} GiB visible to the process",
            "Use at least 2 GiB for Passenger plus cron; reduce DB pool and ML batch sizes otherwise.",
        )
    else:
        audit.add("memory", "Memory limit", WARN, "Could not determine the memory limit.")

    try:
        usage = shutil.disk_usage(BACKEND_ROOT)
        free_gib = usage.free / (1024**3)
        audit.add(
            "disk",
            "Disk space",
            PASS if free_gib >= 2 else WARN,
            f"{free_gib:.1f} GiB free at {BACKEND_ROOT}",
            "Free space for documents, ML artifacts, backups and logs.",
        )
    except OSError as exc:
        audit.add("disk", "Disk space", WARN, f"Could not measure disk: {exc}")


def check_storage(audit: Audit, *, public_html: Path | None) -> None:
    settings = audit.settings
    if settings is None:
        audit.add("storage", "Application storage", FAIL, "Settings are unavailable.")
        return
    for key, value in (
        ("documents", settings.document_storage_path),
        ("ml_artifacts", settings.ml_artifact_path),
    ):
        path = Path(value)
        exists = path.exists()
        writable = exists and os.access(path, os.W_OK)
        audit.add(
            f"storage_{key}",
            f"{key} storage",
            PASS if writable else WARN,
            str(path) if exists else f"{path} does not exist",
            "Create the directory with the application user and keep it outside public_html.",
        )
        if public_html is not None:
            try:
                path.resolve().relative_to(public_html.resolve())
            except ValueError:
                pass
            else:
                audit.add(
                    f"storage_{key}_public",
                    f"{key} storage exposure",
                    FAIL,
                    f"{path} is inside the public document root.",
                    "Move application storage outside public_html.",
                )


def check_logs(audit: Audit, *, log_file: Path | None) -> None:
    log_dir = BACKEND_ROOT / "logs"
    writable = log_dir.is_dir() and os.access(log_dir, os.W_OK)
    audit.add(
        "logs",
        "Application logs",
        PASS if writable else WARN,
        str(log_dir) if writable else f"{log_dir} is missing or not writable",
        "Create backend/logs with mode 700 and point cron output at a log outside public_html.",
    )
    if log_file is not None:
        audit.add(
            "log_file",
            "Cron log file",
            PASS if log_file.is_file() and os.access(log_file, os.R_OK) else WARN,
            str(log_file),
            "Create the log file and verify the account can read it.",
        )


def check_static_http(audit: Audit, *, frontend_url: str | None, timeout: float) -> None:
    if not frontend_url:
        return
    import urllib.request

    try:
        with urllib.request.urlopen(frontend_url.rstrip("/") + "/", timeout=timeout) as response:
            body = response.read(500_000).decode("utf-8", errors="replace")
            status = response.status
            headers = response.headers
    except Exception as exc:
        audit.add(
            "frontend_http",
            "Frontend HTTP",
            FAIL,
            f"{type(exc).__name__}: {exc}",
            "Verify DNS, AutoSSL, document root and the SPA rewrite.",
        )
        return
    audit.add(
        "frontend_http",
        "Frontend HTTP",
        PASS if status == 200 else FAIL,
        f"status={status}",
    )
    audit.add(
        "frontend_spa_marker",
        "Frontend SPA marker",
        PASS if 'id="root"' in body else WARN,
        "root element found" if 'id="root"' in body else "root element not found",
        "Confirm index.html is the React shell.",
    )
    asset = re.search(r'src="([^"]*assets/[^"]+\.js)"', body)
    if asset:
        asset_url = asset.group(1)
        if asset_url.startswith("/"):
            asset_url = frontend_url.rstrip("/") + asset_url
        try:
            with urllib.request.urlopen(asset_url, timeout=timeout) as response:
                cache = response.headers.get("Cache-Control", "")
                audit.add(
                    "frontend_cache",
                    "Immutable asset caching",
                    PASS if "immutable" in cache or "max-age" in cache else WARN,
                    cache or "no Cache-Control header",
                    "Install the caching block in deploy/cpanel/public_html.htaccess.",
                )
        except Exception as exc:
            audit.add(
                "frontend_cache",
                "Immutable asset caching",
                WARN,
                f"asset probe failed: {type(exc).__name__}",
            )
    else:
        audit.add("frontend_cache", "Immutable asset caching", SKIP, "No hashed JS asset found in index.html.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", help="Public API or frontend hostname for TLS checks")
    parser.add_argument("--frontend-url", help="Public frontend URL for HTTP checks")
    parser.add_argument("--public-html", type=Path, help="cPanel public_html directory")
    parser.add_argument("--log-file", type=Path, help="Cron log file to inspect")
    parser.add_argument("--canary-host", help="Optional Canary historian hostname for outbound TLS")
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--skip-network", action="store_true")
    parser.add_argument("--skip-db", action="store_true")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args(argv)

    audit = Audit()
    check_host(audit)
    check_passenger(audit)
    check_settings(audit)
    check_mysql(audit, skip=args.skip_db)
    check_static(audit, public_html=args.public_html)
    check_cron(audit)
    check_network(audit, skip=args.skip_network, timeout=args.timeout, canary_host=args.canary_host)
    check_ssl(audit, domain=args.domain, timeout=args.timeout)
    check_websocket(audit)
    check_resources(audit)
    check_storage(audit, public_html=args.public_html)
    check_logs(audit, log_file=args.log_file)
    check_static_http(audit, frontend_url=args.frontend_url, timeout=args.timeout)

    print("Layer 16 cPanel compatibility audit")
    print(f"Host: {platform.node()}")
    print("")
    for check in audit.checks:
        print(f"[{check.status.upper():7}] {check.label}: {check.detail}")
        if check.remediation and check.status in {WARN, FAIL}:
            print(f"          -> {check.remediation}")

    counts = audit.counts()
    print("")
    print(
        "Summary: "
        f"{counts[PASS]} pass, {counts[WARN]} warn, "
        f"{counts[FAIL]} fail, {counts[SKIP]} skipped"
    )
    if args.json_out:
        payload = {
            "generated_at": datetime.now(UTC).isoformat(),
            "host": platform.node(),
            "checks": [asdict(check) for check in audit.checks],
            "summary": counts,
        }
        args.json_out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"JSON report: {args.json_out}")

    if audit.has_failures():
        print("\nResult: NOT READY for cPanel deployment. Fix every fail first.")
        return 1
    print("\nResult: shell checks passed. Complete the cPanel UI checks and smoke tests.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
