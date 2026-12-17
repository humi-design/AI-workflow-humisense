#!/usr/bin/env python3
"""Run Humisense production smoke tests against a deployed cPanel site.

Public checks need only --base-url. Authenticated checks need a real owner
account. Mutating checks create and delete one uniquely named work item; use
--skip-mutations to keep the smoke run read-only.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

import httpx

PASS = "pass"
WARN = "warn"
FAIL = "fail"
SKIP = "skipped"


class Skipped(Exception):
    pass


@dataclass
class Result:
    name: str
    status: str
    detail: str


class Smoke:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.client = httpx.Client(
            base_url=args.base_url.rstrip("/"),
            timeout=args.timeout,
            follow_redirects=False,
            headers={"Accept": "application/json"},
        )
        self.results: list[Result] = []
        self.token: str | None = None
        self.csrf: str | None = None
        self.organization_id: str | None = None

    def close(self) -> None:
        self.client.close()

    def add(self, name: str, status: str, detail: str) -> None:
        self.results.append(Result(name, status, detail))

    def run(self, name: str, fn: Callable[[], str]) -> None:
        try:
            detail = fn()
        except Skipped as exc:
            self.add(name, SKIP, str(exc))
        except Exception as exc:
            self.add(name, FAIL, f"{type(exc).__name__}: {exc}")
        else:
            self.add(name, PASS, detail)

    def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        headers = dict(kwargs.pop("headers", {}) or {})
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.csrf and method.upper() not in {"GET", "HEAD", "OPTIONS"}:
            headers["X-CSRF-Token"] = self.csrf
        response = self.client.request(
            method,
            f"{self.args.api_prefix}{path}",
            headers=headers,
            **kwargs,
        )
        if response.status_code >= 400:
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:300]}")
        return response

    def json(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self.request(method, path, **kwargs)
        if not response.content:
            return None
        return response.json()

    def public_checks(self) -> None:
        def live() -> str:
            payload = self.json("GET", "/health/live")
            return f"version={payload.get('version', 'unknown')}"

        def ready() -> str:
            payload = self.json("GET", "/health/ready")
            checks = payload.get("checks", {})
            database = checks.get("database", {})
            if database.get("status") != "ok":
                raise RuntimeError(f"database readiness is {database.get('status')!r}")
            return "database=ok"

        def meta() -> str:
            payload = self.json("GET", "/meta")
            return f"environment={payload.get('environment', 'unknown')}"

        self.run("API live", live)
        self.run("API ready", ready)
        self.run("Service metadata", meta)

        if self.args.frontend_url:
            def frontend() -> str:
                response = httpx.get(
                    self.args.frontend_url.rstrip("/") + "/",
                    timeout=self.args.timeout,
                    follow_redirects=False,
                )
                if response.status_code != 200:
                    raise RuntimeError(f"HTTP {response.status_code}")
                if 'id="root"' not in response.text:
                    raise RuntimeError("React root element not found")
                return "React shell served"

            self.run("Frontend", frontend)

    def authenticate(self) -> bool:
        if not self.args.email or not self.args.password:
            self.add("Authentication", SKIP, "SMOKE_EMAIL/SMOKE_PASSWORD not provided")
            return False

        def login() -> str:
            payload = self.json(
                "POST",
                "/auth/login",
                json={
                    "email": self.args.email,
                    "password": self.args.password,
                    "organization_slug": self.args.organization_slug,
                },
            )
            if payload.get("mfa_token"):
                raise Skipped("MFA challenge returned; complete MFA manually before authenticated smoke checks")
            token = payload.get("access_token")
            if not token:
                raise RuntimeError("login returned no access token")
            self.token = token
            self.csrf = payload.get("csrf_token")
            organization = payload.get("organization") or {}
            self.organization_id = organization.get("id")
            return f"user={payload.get('user', {}).get('email', 'unknown')}"

        self.run("Login", login)
        if not self.token:
            return False

        def me() -> str:
            payload = self.json("GET", "/auth/me")
            return f"user={payload.get('user', {}).get('email', 'unknown')}"

        self.run("Authenticated identity", me)
        return True

    def organization_checks(self) -> None:
        def memberships() -> str:
            payload = self.json("GET", "/auth/organizations")
            if not isinstance(payload, list):
                raise RuntimeError("unexpected organizations response")
            return f"{len(payload)} active organization(s)"

        self.run("Organization list", memberships)

        if self.args.switch_organization_id:
            def switch() -> str:
                payload = self.json(
                    "POST",
                    "/auth/switch-organization",
                    json={"organization_id": self.args.switch_organization_id},
                )
                token = payload.get("access_token")
                if not token:
                    raise RuntimeError("switch returned no access token")
                self.token = token
                self.csrf = payload.get("csrf_token")
                organization = payload.get("organization") or {}
                return f"active={organization.get('slug', self.args.switch_organization_id)}"

            self.run("Organization switch", switch)
        else:
            self.add("Organization switch", SKIP, "--switch-organization-id not provided")

    def application_checks(self) -> None:
        self.run("Dashboard summary", lambda: self._summary())
        self.run("Unified Inbox", lambda: self._inbox())
        self.run("Industrial Copilot", lambda: self._copilot())
        self.run("AI Workforce", lambda: self._workforce())
        self.run("Approval read path", lambda: self._approvals())
        self.run("LLM provider configuration", lambda: self._providers())
        if self.args.llm:
            self.run("LLM provider call", lambda: self._llm_completion())
        else:
            self.add("LLM provider call", SKIP, "pass --llm to make a billable provider call")
        if not self.args.skip_mutations:
            self.run("Work item mutation and persistence", lambda: self._work_item_mutation())
        else:
            self.add("Work item mutation", SKIP, "--skip-mutations set")

    def _summary(self) -> str:
        payload = self.json("GET", "/mini/summary")
        return f"open_work={payload.get('open_count', 'n/a')} attention={payload.get('needs_attention_count', 'n/a')}"

    def _inbox(self) -> str:
        self.json("GET", "/inbox/poll")
        page = self.json("GET", "/inbox/items?limit=5")
        if not isinstance(page, dict) or "items" not in page:
            raise RuntimeError("unexpected inbox response")
        return f"total={page.get('total', 'n/a')} page_items={len(page.get('items', []))}"

    def _copilot(self) -> str:
        payload = self.json("GET", "/copilot/context")
        return f"assets={len(payload.get('assets', []))} lines={len(payload.get('production_lines', []))}"

    def _workforce(self) -> str:
        overview = self.json("GET", "/workforce/overview")
        tools = self.json("GET", "/workforce/tools")
        return f"agents={overview.get('active_agents', 'n/a')} tools={len(tools) if isinstance(tools, list) else 'n/a'}"

    def _approvals(self) -> str:
        payload = self.json("GET", "/approvals?limit=5")
        if not isinstance(payload, list):
            raise RuntimeError("unexpected approvals response")
        return f"{len(payload)} approval(s) visible"

    def _providers(self) -> str:
        payload = self.json("GET", "/ai/providers")
        if not isinstance(payload, list):
            raise RuntimeError("unexpected providers response")
        enabled = [item for item in payload if item.get("enabled")]
        return f"{len(payload)} provider(s), {len(enabled)} enabled"

    def _llm_completion(self) -> str:
        payload = self.json(
            "POST",
            "/ai/complete",
            json={
                "messages": [{"role": "user", "content": "Reply with the word operational."}],
                "max_tokens": 16,
                "temperature": 0,
            },
        )
        if not payload.get("content"):
            raise RuntimeError("completion returned no content")
        return f"provider={payload.get('provider')} model={payload.get('model')}"

    def _work_item_mutation(self) -> str:
        source_record_id = f"layer16-smoke-{uuid.uuid4()}"
        created = self.json(
            "POST",
            "/work-items",
            json={
                "source": "layer16-smoke",
                "source_record_id": source_record_id,
                "title": "Layer 16 deployment smoke test",
                "description": "Created by deploy/cpanel/smoke_test.py and deleted immediately.",
                "priority": "normal",
            },
        )
        work_item_id = created.get("id")
        if not work_item_id:
            raise RuntimeError("work item create returned no id")
        try:
            fetched = self.json("GET", f"/work-items/{work_item_id}")
            if fetched.get("id") != work_item_id:
                raise RuntimeError("created work item was not persisted")
            updated = self.json(
                "PATCH",
                f"/work-items/{work_item_id}",
                json={"title": "Layer 16 deployment smoke test (updated)"},
            )
            if "updated" not in str(updated.get("title", "")):
                raise RuntimeError("work item update was not persisted")
            return f"created, read and updated {work_item_id}"
        finally:
            self.client.request(
                "DELETE",
                f"{self.args.api_prefix}/work-items/{work_item_id}",
                headers={"Authorization": f"Bearer {self.token}"},
            )

    def cron_check(self) -> None:
        if not self.args.run_cron:
            self.add("Cron entrypoint", SKIP, "pass --run-cron to execute db-check")
            return
        backend = self.args.backend_root
        if backend is None:
            self.add("Cron entrypoint", SKIP, "--backend-root not provided")
            return

        def run() -> str:
            command = [
                sys.executable,
                "-m",
                "app.tasks.cli",
                "run",
                "db-check",
                "--retries",
                "1",
            ]
            result = subprocess.run(
                command,
                cwd=backend,
                capture_output=True,
                text=True,
                timeout=self.args.cron_timeout,
                check=False,
            )
            if result.returncode != 0:
                raise RuntimeError(
                    f"exit={result.returncode} stderr={result.stderr[-500:]}"
                )
            return "db-check completed"

        self.run("Cron entrypoint", run)

    def log_check(self) -> None:
        if not self.args.log_file:
            self.add("Log file", SKIP, "--log-file not provided")
            return

        def check() -> str:
            path = Path(self.args.log_file)
            if not path.is_file():
                raise RuntimeError(f"{path} does not exist")
            with path.open("rb") as handle:
                handle.seek(0, 2)
                size = handle.tell()
                handle.seek(max(0, size - 4096))
                tail = handle.read().decode("utf-8", errors="replace")
            if "event" not in tail and "message" not in tail:
                raise RuntimeError("log tail contains no task/application event")
            return f"{path} readable ({size} bytes)"

        self.run("Log file", check)

    def report(self, json_out: Path | None) -> int:
        for result in self.results:
            print(f"[{result.status.upper():7}] {result.name}: {result.detail}")
        counts = {
            status: sum(1 for result in self.results if result.status == status)
            for status in (PASS, WARN, FAIL, SKIP)
        }
        print(
            f"\nSummary: {counts[PASS]} pass, {counts[WARN]} warn, "
            f"{counts[FAIL]} fail, {counts[SKIP]} skipped"
        )
        if json_out:
            json_out.write_text(
                json.dumps(
                    {
                        "generated_at": datetime.now(UTC).isoformat(),
                        "base_url": self.args.base_url,
                        "results": [asdict(result) for result in self.results],
                        "summary": counts,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(f"JSON report: {json_out}")
        if counts[FAIL]:
            print("\nResult: smoke tests FAILED")
            return 1
        print("\nResult: smoke tests passed")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--frontend-url")
    parser.add_argument("--api-prefix", default="/api/v1")
    parser.add_argument("--email")
    parser.add_argument("--password")
    parser.add_argument("--organization-slug")
    parser.add_argument("--switch-organization-id")
    parser.add_argument("--llm", action="store_true", help="Make one billable LLM completion call")
    parser.add_argument("--skip-mutations", action="store_true")
    parser.add_argument("--run-cron", action="store_true")
    parser.add_argument("--backend-root", type=Path)
    parser.add_argument("--cron-timeout", type=float, default=120)
    parser.add_argument("--log-file", type=Path)
    parser.add_argument("--timeout", type=float, default=20)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args(argv)

    smoke = Smoke(args)
    try:
        smoke.public_checks()
        if smoke.authenticate():
            smoke.organization_checks()
            smoke.application_checks()
        smoke.cron_check()
        smoke.log_check()
        return smoke.report(args.json_out)
    finally:
        smoke.close()


if __name__ == "__main__":
    raise SystemExit(main())
