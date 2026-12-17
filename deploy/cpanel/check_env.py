#!/usr/bin/env python3
"""Validate the cPanel production environment without printing secrets."""

from __future__ import annotations

import argparse
import stat
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=BACKEND_ROOT / ".env")
    parser.add_argument("--public-html", type=Path)
    args = parser.parse_args(argv)

    failures: list[str] = []
    warnings: list[str] = []

    def fail(message: str) -> None:
        failures.append(message)

    def warn(message: str) -> None:
        warnings.append(message)

    if not args.env_file.is_file():
        fail(f"{args.env_file} does not exist")
    else:
        mode = stat.S_IMODE(args.env_file.stat().st_mode)
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            fail(f"{args.env_file} mode is {mode:o}; set chmod 600")

    try:
        from app.core.config import Settings

        settings = Settings()
    except Exception as exc:
        print(f"FAIL settings: {type(exc).__name__}: {exc}")
        return 1

    print(f"Environment: {settings.environment}")
    print(f"Database: {settings.database_url_safe}")
    print(f"Allowed hosts: {', '.join(settings.allowed_hosts)}")
    print(f"CORS origins: {', '.join(settings.cors_origins)}")

    if not settings.is_production:
        fail("ENVIRONMENT must be production")
    if settings.debug:
        fail("DEBUG must be false")
    if settings.enable_docs:
        fail("ENABLE_DOCS must be false")
    if not settings.cookie_secure:
        fail("COOKIE_SECURE must be true")
    if not settings.cors_origins:
        fail("CORS_ORIGINS must list the frontend origin")
    if "*" in settings.cors_origins:
        fail("CORS_ORIGINS cannot contain a wildcard")
    if not settings.allowed_hosts:
        fail("ALLOWED_HOSTS must list the API hostname")
    if any(host in {"localhost", "127.0.0.1", "testserver", "*"} for host in settings.allowed_hosts):
        fail("ALLOWED_HOSTS still contains a local or wildcard host")
    if settings.log_format != "json":
        warn("LOG_FORMAT should be json on cPanel")
    if settings.email_transport != "smtp":
        warn("EMAIL_TRANSPORT is not smtp; verification and reset email will not be delivered")
    elif not (settings.smtp_use_tls or settings.smtp_use_ssl):
        fail("SMTP must use TLS or SSL")
    if not settings.webauthn_rp_id or not settings.webauthn_origin:
        warn("WEBAUTHN_RP_ID and WEBAUTHN_ORIGIN are not both set")
    if settings.trust_forwarded_headers and not settings.trusted_proxy_ips:
        fail("TRUSTED_PROXY_IPS is required when TRUST_FORWARDED_HEADERS=true")
    if settings.connector_allow_private_networks:
        fail("CONNECTOR_ALLOW_PRIVATE_NETWORKS must be false on a public host")
    if settings.connector_allow_insecure_http:
        fail("CONNECTOR_ALLOW_INSECURE_HTTP must be false on a public host")
    if settings.llm_allow_insecure_http:
        fail("LLM_ALLOW_INSECURE_HTTP must be false on a public host")
    if settings.db_pool_size > 10:
        warn("DB_POOL_SIZE is above 10; cPanel MySQL accounts often have a low connection cap")
    if settings.metrics_enabled and not settings.metrics_token:
        warn("METRICS_TOKEN is empty; /metrics will return 404 in production")
    if settings.retention_dry_run:
        warn("RETENTION_DRY_RUN is still true; retention will not delete data")
    if "humisense_dev_pw" in settings.database_url:
        fail("DATABASE_URL uses the local development password")
    if not settings.database_url.startswith("mysql+aiomysql://"):
        fail("DATABASE_URL must use mysql+aiomysql://")

    if args.public_html is not None:
        for label, value in (
            ("DOCUMENT_STORAGE_PATH", settings.document_storage_path),
            ("ML_ARTIFACT_PATH", settings.ml_artifact_path),
        ):
            try:
                Path(value).resolve().relative_to(args.public_html.resolve())
            except ValueError:
                continue
            fail(f"{label} is inside public_html")

    if warnings:
        print("\nWarnings:")
        for warning in warnings:
            print(f"- {warning}")
    if failures:
        print("\nFailures:")
        for failure in failures:
            print(f"- {failure}")
        print("\nResult: NOT READY")
        return 1
    print("\nResult: production environment checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
