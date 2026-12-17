# Testing

## Prerequisites

- Docker with Compose, or an existing MySQL 8 instance.
- Python 3.11+ and Node.js 22+.
- No test uses SQLite. The backend suite runs against real MySQL so migrations,
  collations and driver behaviour match production.

```bash
docker compose up -d mysql

cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
alembic upgrade head
```

The default test URL is:

```text
mysql+aiomysql://humisense:humisense_dev_pw@127.0.0.1:3306/humisense_test?charset=utf8mb4
```

Override it with `TEST_DATABASE_URL`. The fixture creates the test database if
the account has `CREATE` privilege, runs `alembic upgrade head`, and deletes
all registered tables between tests.

## Commands

| Gate | Command |
|---|---|
| Backend lint | `cd backend && .venv/bin/ruff check .` |
| Backend tests | `cd backend && .venv/bin/python -m pytest -q` |
| One backend test | `cd backend && .venv/bin/python -m pytest tests/test_auth.py -k refresh` |
| Migration drift | `cd backend && .venv/bin/alembic check` |
| Migration round trip | `cd backend && .venv/bin/alembic downgrade base && .venv/bin/alembic upgrade head` |
| Frontend typecheck | `cd frontend && npm run typecheck` |
| Frontend tests | `cd frontend && npm test -- --run` |
| Frontend build | `cd frontend && npm run build` |
| Browser E2E | `cd frontend && npx playwright install chromium && npx playwright test` |
| npm audit | `cd frontend && npm audit --audit-level=high` |

## Layer 06 ML tests

`backend/tests/test_ml_intelligence.py` runs against real MySQL and covers:

- tenant isolation for findings and model registry;
- data-quality assessment and method recommendation;
- anomaly inference, structured findings, inference logs and feedback;
- dedupe/cooldown suppression counters;
- chronological forecasting and production trend;
- classifier gating (`not_trained`, no probability);
- model lifecycle, audit events and rollback;
- viewer/operator/admin permissions;
- Isolation Forest training, checksum-verified inference and tamper rejection;
- drift shift detection and small-sample refusal;
- deterministic synthetic data and quality-report detection.

```bash
cd backend
.venv/bin/pytest -q tests/test_ml_intelligence.py
```

## Backend coverage map

| Area | Files | What is verified |
|---|---|---|
| Configuration | `tests/test_config.py` | Environment validation, production guards, secret handling |
| Database and migrations | `tests/test_database.py` | MySQL connectivity, Alembic head, tenant isolation, uniqueness |
| Core data | `tests/test_core_data.py` | 25-entity schema, task lifecycle, approvals, soft delete, telemetry |
| API contracts | `tests/test_api_work.py` | CRUD, pagination, permissions, cross-tenant denial, self-approval denial |
| Authentication | `tests/test_auth.py` | Registration, login, refresh rotation/reuse, logout, reset, invitations, role escalation |
| Security primitives | `tests/test_security.py` | Argon2id, JWT expiry/tamper/issuer/audience/algorithm, tenant guard, CORS |
| MFA and email | `tests/test_security_layer.py` | TOTP, recovery-code reuse, organization policy, outbox, platform lifecycle |
| Connectors | `tests/test_connectors.py` | Registry, encrypted credentials, CSV, webhook HMAC, dedupe, retry, quarantine |
| Canary adapter | `tests/test_canary_connector.py` | Auth header, tag-data fixture parsing, normalization, credential redaction |
| 05F completion | `tests/test_05f_completion.py` | Task comments, approval expiry, audit manifest, document lifecycle, REST polling and SSRF, demo seed |
| Layer 06 platform | `tests/test_layer06_platform.py` | Provider isolation, agent runs, workflows, ML, retention, alerts, telemetry aggregation and audit tamper detection |
| Operations | `tests/test_tasks.py` | Cron task registry, CLI, unknown task failure |
| Layer 16 cPanel | `tests/test_layer16_cpanel.py` | WSGI lifespan adapter, MySQL cross-process task lock, retry/attempt persistence |
| Health/errors/logging | `tests/test_health.py`, `tests/test_errors.py` | Liveness/readiness, request IDs, security headers, error envelope |

## Frontend coverage map

| Area | Files | What is verified |
|---|---|---|
| Application shell | `src/App.test.tsx` | Auth bootstrap, protected shell, navigation, live work-item creation |
| Login | `src/pages/login.test.tsx` | Sign-in and MFA challenge UI |
| API client | `src/lib/api/client.test.ts` | Error envelope, timeout, request IDs |
| Formatting | `src/lib/format.test.ts` | Date and relative-time formatting |
| Components | `src/components/*.test.tsx` | Module grid and system status card |

## Browser E2E

The Playwright suite contains seven specs: security (unauthenticated redirect,
security settings and ML intelligence), workforce, production, companion and
Mini. It starts the Vite dev server, starts the FastAPI server, uses a dedicated
test database and clears the registration rate-limit bucket. It is not a
substitute for a full WebAuthn ceremony test.

The cPanel smoke test is separate: `deploy/cpanel/smoke_test.py` runs against a
deployed site and covers health, login, organization list/switch, dashboard,
inbox, Copilot, workforce, approvals, providers, optional LLM, work-item CRUD,
cron and logs. A local authenticated dry run passed 15 checks with 2 skipped
(no second organization and no billable LLM call). The real cPanel run remains
BLOCKED.

## Security test gaps

The following are not yet automated:

- Concurrent refresh from two tabs (server row locking is implemented; no
  parallel browser test).
- WebAuthn assertion ceremony in a real browser.
- Webhook replay after a successful delivery (HMAC and dedupe are tested).
- Live Canary historian connectivity.
- Real cPanel deployment and backup/restore drill.

## CI

`.github/workflows/ci.yml` runs backend lint, fresh-database migrations,
migration downgrade/upgrade, backend tests, `pip-audit`, frontend typecheck,
frontend tests, production build, `npm audit` and TruffleHog. Remote execution
must be confirmed in the GitHub Actions UI before it is treated as evidence.
