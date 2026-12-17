# Implementation Log — Layers 00–02 Audit

Audit date: 2026-12-05 (environment clock)
Repository: `AI-workflow-humisense`
Branch: `feat/layer-02-core-data-architecture`
Scope: repository audit only. No new product functionality was implemented during this audit.

## 1. Work completed

- Inventoried the backend, frontend, migrations, tests and documentation.
- Inspected every SQLAlchemy model and the three Alembic revisions.
- Enumerated the actual API surface from the live OpenAPI document rather than relying on route files alone.
- Inspected authentication primitives, tenant context, API dependencies and role checks.
- Inspected frontend routing, session storage, organization switching, profile menu and page-level API usage.
- Mapped each requested Layer 02 entity to its model, table, repository, service, API route, frontend surface and tests.
- Ran backend lint and tests against real MySQL 8.
- Ran frontend typecheck, tests and production build.
- Verified Alembic state, drift, downgrade and upgrade.
- Started the backend and verified liveness, readiness and metadata endpoints.
- Started Vite and verified the `/api/v1` development proxy.
- Created `docs/DEVELOPMENT_TRACKER.md` with per-feature status, priority, gaps, implementation steps, tests and completion criteria.
- Created this implementation log.

## 2. Files changed by the audit

| File | Change |
|---|---|
| `docs/DEVELOPMENT_TRACKER.md` | Created. Full Layer 00–02 audit matrix and remediation tracker. |
| `docs/IMPLEMENTATION_LOG.md` | Created. This audit record. |

No application, test, migration, configuration or frontend source file was modified. No code was deleted or overwritten.

## 3. Commands executed

### Repository inventory

```bash
git status --short
git branch --show-current
find . -maxdepth 2 -type f ...
find backend/app -maxdepth 2 -type d
find backend/app/api -type f
find backend/tests -maxdepth 2 -type f
find frontend/src -maxdepth 3 -type f
wc -l backend/app/models/*.py backend/app/schemas/*.py backend/app/services/*.py backend/app/repositories/*.py backend/app/security/*.py
```

### Backend verification

```bash
cd backend
source .venv/bin/activate
python -V
ruff check . --output-format concise
pytest -q
pytest --collect-only -q
alembic current
alembic check
alembic downgrade -1
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000
curl -sS -o /tmp/audit-live.json -w '%{http_code}' http://127.0.0.1:8000/api/v1/health/live
curl -sS -o /tmp/audit-ready.json -w '%{http_code}' http://127.0.0.1:8000/api/v1/health/ready
curl -sS -o /tmp/audit-meta.json -w '%{http_code}' http://127.0.0.1:8000/api/v1/meta
curl -sS http://127.0.0.1:8000/api/v1/openapi.json -o /tmp/audit-openapi.json
```

### Frontend verification

```bash
cd frontend
npm run typecheck
npm test -- --run
npm run build
npm run dev -- --host 127.0.0.1
curl -sS -o /tmp/audit-proxy.json -w '%{http_code}' http://127.0.0.1:5173/api/v1/health
curl -sS -o /tmp/audit-index.html -w '%{http_code}' http://127.0.0.1:5173/
```

### Database inspection

```bash
python - <<'PY'
# Connected with the application DATABASE_URL and ran SHOW TABLES plus COUNT(*)
PY
```

## 4. Actual test results

### Backend

```text
ruff check . --output-format concise
All checks passed!

pytest -q
91 passed, 1 warning in 4.46s
```

The single warning is:

```text
StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated;
install `httpx2` instead.
```

It is a dependency deprecation warning, not a product failure.

Backend tests by file:

| File | Tests |
|---|---:|
| `test_api_work.py` | 9 |
| `test_config.py` | 17 |
| `test_connectors.py` | 8 |
| `test_core_data.py` | 11 |
| `test_database.py` | 8 |
| `test_errors.py` | 4 |
| `test_health.py` | 11 |
| `test_llm.py` | 7 |
| `test_security.py` | 11 |
| `test_tasks.py` | 5 |
| **Total** | **91** |

### Frontend

```text
npm run typecheck
passed

npm test -- --run
5 test files passed
25 tests passed

npm run build
✓ 2329 modules transformed
✓ built in 2.38s
```

### Runtime checks

| Check | Result |
|---|---|
| Backend startup | `application_starting` then `database_connected` |
| `GET /api/v1/health/live` | `200` |
| `GET /api/v1/health/ready` | `200`; MySQL `ok`; latency `1.31 ms` |
| `GET /api/v1/meta` | `200` |
| Vite `/api/v1/health` proxy | `200` |
| Vite index page | `200` |
| Alembic current | `e0c97c9772f2 (head)` |
| Alembic check | No new upgrade operations detected |
| Alembic downgrade/upgrade | Passed |
| Database tables | 31 (30 business tables plus `alembic_version`) |

## 5. Failures and anomalies

### Product and test failures

None. All executed backend and frontend tests passed.

### Environment anomalies

- `docker compose ps` returned `permission denied` for `/var/run/docker.sock`. This did not block verification because MySQL was already running and reachable through the application and test suite.
- The environment clock reports 2026-12-05 while the task prompt reported 2026-12-03. The audit date uses the environment clock.

### Audit findings that are not command failures

- No authentication API exists. The live OpenAPI document contains no `/auth/*`, `/organizations`, or `/users` management routes.
- The API is protected only by bearer tokens that must be minted outside the application, for example by tests or internal tooling.
- The frontend has no login, registration, logout, protected-route guard or session bootstrap.
- The frontend organization switcher changes demo React state only.
- All Layer 02 entities have models and tables, but most do not have a frontend workflow.
- Several entities have no dedicated tests: connected accounts, documents and knowledge records.
- Audit logging is implemented only for connector lifecycle and ingestion.
- Any authenticated user can decide approvals and manage connectors because permissions are stored but not enforced.

## 6. Decisions made during the audit

1. **Did not implement missing features.** The request was an audit; code changes were limited to the two requested documentation files.
2. **Used live evidence, not prompt claims.** Statuses were based on source inspection, OpenAPI enumeration, database tables and executed commands.
3. **Treated all 24 Layer 02 entities as schema-complete.** Each requested entity has a model and an Alembic-created table. The audit then assessed API, service, frontend and test completeness separately.
4. **Marked backend-only entities as PARTIAL or UNVERIFIED at product level.** A model plus API does not count as a complete product feature when the user-facing workflow is absent.
5. **Marked authentication as MISSING, not PARTIAL.** Password hashing and token helpers exist, but there is no registration, login, refresh, revocation, logout or membership flow.
6. **Marked tenant isolation as PARTIAL.** Repository scoping and cross-tenant tests are strong, but `get_principal` trusts JWT claims without checking user active status or organization membership.
7. **Did not seed demo users or credentials.** This preserves the repository's no-fake-auth rule. The frontend demo data remains clearly labelled as demo.
8. **Kept Layer 00 COMPLETE.** The foundation builds, starts, connects to MySQL, migrates, serves health endpoints and has passing tests.
9. **Kept Layer 01 as the top priority.** It contains the largest security gap and blocks safe production use of Layer 02.
10. **Kept Layer 02 as partial product work.** The schema is broad and the backend is substantial, but CRUD, authorization, audit and UI coverage are uneven.

## 7. Current conclusion

| Layer | Assessment |
|---|---|
| Layer 00 | Complete and verified. |
| Layer 01 | Not complete. Authentication and session lifecycle are missing; RBAC and tenant identity checks are partial. This is the highest-risk gap. |
| Layer 02 | Schema complete for all requested entities; backend implementation is broad but uneven; product UI and several CRUD/test paths remain incomplete. |

The next engineering priority should be Layer 01, specifically registration, login, refresh rotation, revocation, logout, membership, permission enforcement and frontend route protection. Layer 02 UI and CRUD work should follow, with approvals and connector administration authorized before exposure.


---

## Post-audit implementation (2026-12-05)

Layer 01 was implemented after the audit. The audit findings above remain the
historical record; this section records what changed.

### Backend

- Added `organization_memberships`, `organization_invitations`, `auth_sessions`,
  `revoked_access_tokens`, `password_reset_tokens` and
  `email_verification_tokens`; added `users.last_login_at`.
- Added migration `fe0bb3de552f_authentication_and_membership.py` with a working
  upgrade and downgrade, default permission/role seeding and membership
  backfill for existing users.
- Added `AuthService`: registration, login, refresh rotation with reuse
  detection, logout, logout-all, session listing, organization switching,
  invitations, password reset, email verification, membership updates and role
  assignment/removal.
- Added `AuthSessionRepository`, token repositories, membership repository and
  identity repository extensions.
- Extended `get_principal` to require `sid`, validate the server-side session,
  check the access-token revocation list, load the active membership and resolve
  permissions from the database.
- Added `app/security/authorization.py`, a central route-to-permission map wired
  into the v1 router. Organization routes keep fine-grained dependencies.
- Added CSRF double-submit verification for refresh and logout.
- Added audit records for login failures, refresh reuse, logout, password reset,
  email verification, memberships, roles and approval decisions.
- Added 10 end-to-end auth tests and updated existing tests to use real sessions,
  memberships and permissions.

### Frontend

- Added `AuthProvider` with refresh-cookie bootstrap, proactive access-token
  refresh, login, registration, logout and organization switching.
- Added `/login` and `/register` pages and `RequireAuth`/`PublicOnly` guards.
- Access tokens are kept in memory only; refresh tokens stay in HttpOnly cookies.
- Replaced demo user/organization identity in the shell, topbar, profile menu,
  home page and settings with the authenticated session.
- Added a sign-in integration test.

### Verification

```text
Backend: 101 passed, 1 Starlette httpx deprecation warning
Frontend: 26 passed in 6 files
Frontend typecheck/build: passed
Ruff: passed
Alembic head: fe0bb3de552f; check clean; downgrade/upgrade round trip passed
Runtime: uvicorn started; live/ready/meta returned 200
Auth smoke: register 201, me 200, refresh 200, old access after rotation 401,
            logout 200, access after logout 401
```

## Follow-up identity hardening

After the first auth slice, login failures were made generic, existing users
gained password-verified acceptance of invitations to a second organization,
and email became globally unique (`9c1a4b7d2e10`) so one person has one identity
across tenants. The frontend now sends cookies with cross-subdomain API calls,
and session bootstrap is StrictMode-safe.

Final verification: 107 backend tests, 26 frontend tests, Alembic head
`9c1a4b7d2e10`, `alembic check` clean.

## Layer 05A — authentication, authorization and multi-tenant security

This layer extended the existing auth slice rather than rebuilding it.

### Backend

- Added migration `2645bbcf9557_layer_05a_security_and_email.py` with a working
  downgrade and upgrade.
- Added TOTP MFA (`user_mfa`, `mfa_recovery_codes`), one-time challenge tokens,
  encrypted secrets and Argon2id-hashed recovery codes.
- Added organization `mfa_required` enforcement in `get_principal` with a narrow
  enrollment allow-list.
- Added database-backed rate limits, account lockout with capped backoff,
  security events, admin notifications and optional alert email.
- Added the transactional `email_outbox` and `email_delivery_logs`, SMTP and
  console providers, templates and the `email-outbox` cron task.
- Added platform-only organization lifecycle routes gated by `users.is_superuser`,
  with audit, lifecycle history, security events and tenant session revocation.
- Added member unlock, MFA reset, permissions, role assignment and invitation
  resend/revoke routes.
- Added Layer 05A tests for registration email outbox, MFA enrollment/challenge
  replay, organization MFA policy and real outbox delivery.

### Frontend

- Added members and security settings panels, MFA enrollment, forgot/reset
  password, verify email and accept invitation pages.
- `AuthSession` carries `mfaEnabled` and `mfaEnrollmentRequired`; `RequireAuth`
  redirects non-enrolled users to `/mfa-enrollment`.
- Added sign-in MFA challenge coverage.

### Verification

```text
Backend: 112 passed, 1 Starlette httpx deprecation warning
Frontend: 27 passed in 6 files
Frontend typecheck/build: passed (548 kB JS chunk warning)
Ruff: passed
Alembic head: 2645bbcf9557; check clean; downgrade/upgrade round trip passed
Runtime: uvicorn started; live/ready/meta returned 200
Vite proxy: /api/v1/health returned 200
Outbox smoke: register 201 -> email-outbox sent -> context cleared
Authorization smoke: sessions 200, me 200, platform 403 for a tenant owner
```

Known limitations are tracked in `docs/LAYER_05A_SECURITY_REPORT.md`.

## Layer 05B — Tenant security hardening (2026-12-05)

### Backend

- Added migration `a1b2c3d4e5f6_layer_05b_tenant_security.py` with a tested
  downgrade/upgrade round trip.
- Added tenant SMTP, sender identity and branding columns to `organizations`.
- Added `webauthn_credentials` and `webauthn_challenges`, the passkey service,
  repository methods and `/auth/passkeys/*` endpoints.
- Added `STEP_UP_TTL_MINUTES`, `create_step_up_token`, `require_step_up` and
  `POST /auth/step-up`; guarded platform lifecycle and tenant SMTP changes.
- Added outbox stats/list/retry endpoints and per-organization SMTP dispatch
  through `SensitiveDataCipher`.
- Added `rate-limits clear --scope` to the task CLI for local E2E resets.

### Frontend

- Added passkey sign-in, passkey management, active-session revocation and
  tenant email/branding settings.
- Added the platform organization lifecycle panel.
- Added route-level code splitting and Playwright browser tests.

### Verification

```text
Backend: 115 passed
Frontend: 27 passed in 6 files
Browser E2E: 2 passed (Playwright + Chromium)
Frontend typecheck/build: passed
Ruff: passed
Alembic head: a1b2c3d4e5f6; check clean; downgrade/upgrade round trip passed
Runtime: uvicorn started; live/ready/meta returned 200
npm audit: 0 vulnerabilities (vitest 5.1.2)
```

## Milestone 05A–05E audit and completion (2026-12-07)

### Audit

- Started Docker, ran `mysql:8.4`, applied migrations to the development
  database and ran the full baseline suite against MySQL.
- Created `docs/MASTER_MILESTONE_AUDIT.md` with a capability-level matrix.
- Confirmed 05A/05B authentication and tenancy are substantially complete;
  remaining gaps are domain breadth, connector depth, management UI and
  deployment verification.

### Security and workflow changes

- Rejected self-approval in `ApprovalService.decide` and added an API assertion.
- Added invalid-issuer, wrong-algorithm, password-reset reuse, invitation reuse
  and MFA recovery-code reuse tests.
- Removed the Inbox local-only work-item fallback; create and approval decisions
  now call the API, invalidate queries and surface errors.
- Added cross-tab logout via `BroadcastChannel` without broadcasting tokens.
- Implemented the Canary Views Read API adapter (`getUserToken`, `browseNodes`,
  `browseTags`, `getTagData`) with fixture tests. Live historian verification is
  BLOCKED.
- Extended CI with frontend typecheck, fresh-database migration round trip,
  `pip-audit`, `npm audit` and TruffleHog.

### Documentation

- Added `MASTER_MILESTONE_AUDIT.md`, `DATABASE_SCHEMA.md`, `API_REFERENCE.md`,
  `CONNECTORS.md`, `TESTING.md`, `DEPLOYMENT_CPANEL.md`,
  `BACKUP_AND_RECOVERY.md` and `KNOWN_LIMITATIONS.md`.
- Updated `README.md`, `AGENTS.md`, `DEVELOPMENT_TRACKER.md` and `SECURITY.md`.

### Verification

```text
Backend: 120 passed, 1 Starlette httpx deprecation warning
Frontend: 27 passed in 6 files
Frontend typecheck/build: passed
Browser E2E: 2 passed
Ruff: passed
Alembic head: a1b2c3d4e5f6; development DB migrated; test DB head verified
npm audit: 0 vulnerabilities
Canary fixture tests: 2 passed
```

Known blockers: real Canary historian verification, real cPanel deployment and
restore drill, connector management UI, documents/knowledge UI.

## Layer 06 — ML intelligence (2026-12-07)

### Backend

- Added `app/ml/contracts.py`, `adapter.py`, `assessment.py`, `methods.py`,
  `features.py`, `anomaly.py`, `forecasting.py`, `drift.py`, `findings.py`,
  `artifacts.py`, `registry.py`, `training.py`, `inference.py` and
  `synthetic.py`.
- Added `ml_intelligence` API routes, ML schemas, `ML_OPERATE` permission,
  `ml-training` cron task and `app/cli/ml_synthetic.py`.
- Added migration `e2b3c4d5e6f7` for model evaluations, reference distributions,
  training jobs, inference logs, quality reports, findings, feedback, suppressed
  findings and method recommendations.
- Findings support dedupe, cooldown, per-machine hourly caps, suppression
  counters, acknowledgement, resolution and feedback. Feedback does not retrain
  or promote automatically.
- Model registry lifecycle is `trained -> shadow -> active -> retired`, with one
  active version per scope, audit events and explicit rollback. Isolation Forest
  artifacts are SHA-256 verified before loading.
- Forecasting uses chronological holdouts and a seasonal-naive baseline.
  Classifiers are gated and return no probability until labelled data is
  eligible. Drift uses PSI and KS monitoring only.

### Frontend

- Added `/ml` route, navigation entry and `src/pages/ml-intelligence.tsx`:
  assessment, anomaly scan, forecast, production trend, findings review,
  feedback/acknowledge/resolve, model training and lifecycle actions.
- Added typed ML client functions and tests in `src/lib/api/ai.test.ts`.

### Verification

```text
Backend: 160 passed, 1 Starlette httpx deprecation warning
Frontend: 31 passed in 8 files
Frontend lint/typecheck/build: passed
Ruff: passed
Alembic head: e2b3c4d5e6f7
Health: /api/v1/health/live and /ready return 200 with database ok
Unauthenticated /api/v1/ml/overview returns 401
```

Known blockers: no labelled industrial validation set for anomaly precision or
supervised classification; no live customer historian or cPanel deployment was
used for this layer.

## Layer 07 — Industrial Copilot (2026-12-07)

Implemented an evidence-grounded industrial decision-support surface. Python
resolves tenant scope, intent, time windows, facts and calculations before an
optional provider call. Evidence records preserve provenance, quality, synthetic
flags and limitations; missing sources are reported as `no_data` or
`unavailable`. LLM output is schema-validated and cited evidence IDs are filtered
to the retrieved set, with a deterministic fallback when no provider is
configured.

Actions are drafts. Submission creates a task and an existing approval; approval
requires a different user with `approval.decide`; editing cancels the old
approval. External email/Teams delivery remains unsupported until a connector is
approved. Added knowledge ingestion with PDF/DOCX extraction, Gemini support,
migration `f3c4d5e6a7b8`, permissions, CLI sync, API and `/copilot` UI.

## Layer 08 — Unified Inbox (2026-12-16)

Implemented a tenant-scoped inbox read model over existing work. `WorkItem`,
linked `Task`, standalone `Task`, `Anomaly`, unlinked `Document` and
`CopilotInvestigation` records are mapped into one queue without copying data
into an inbox table. Categories cover needs-attention, my tasks, AI working,
AI partial, AI completed, awaiting approval, waiting on others, industrial
alerts and completed.

Added `GET /api/v1/inbox/items`, `/inbox/poll`, item detail, assignment,
priority, status, resolve, reopen and comment routes with `work.read`/
`work.write` permissions. Mutations resolve the owning entity inside the tenant
and write audit events. Approval decisions stay on the existing approval route
with the separation-of-duties check.

Added notifications for high-priority unassigned work, assignment, approval
requests/decisions, AI results and overdue work, plus the `inbox-overdue` cron
task. Migration `a8b9c0d1e2f3` adds work-item resolution/creator columns,
anomaly assignment/priority and `inbox_comments`.

The frontend `/inbox` page now has category tabs, filters, search, sorting,
pagination, a two-pane queue/detail view, assignment, priority, status,
resolve/reopen, comments, approvals, AI work, documents, recommendations,
source payload and audit trail. The sidebar badge polls the API instead of
hardcoding a count, and notifications deep-link to the selected item.

### Verification

```text
Backend: 176 passed, 1 Starlette httpx deprecation warning
Frontend: 40 passed in 11 files
Playwright: 3 passed
Frontend lint/typecheck/build: passed
Ruff check/format: passed
Alembic head: a8b9c0d1e2f3; downgrade/upgrade round trip passed
```


## Layer 10 — Humisense AI Companion (2026-12-16)

Implemented a private per-user companion over the existing collaboration,
work, industrial, Copilot, workforce, approval and LLM interfaces.

- Added `app/companion/{contracts,context,service}.py` with a bounded,
  permission-aware context assembler and a conversation service.
- Added `app/schemas/companion.py` and `/api/v1/companion` routes for create,
  list/search, detail, rename, delete, send and handoff.
- Added `copilot.read`/`copilot.use` route authorization. Explicit sources
  additionally enforce `work.read`, `industrial.read`, `copilot.read` or
  `copilot.manage`; foreign and cross-tenant records return `404`.
- Added deterministic fallback answers, citation filtering, source section
  statuses and prompt-injection-resistant document handling.
- Added task, report, workforce, investigation and approval handoffs. Approval
  handoffs preserve separation of duties and never execute automatically.
- Added `companion_conversations` retention handling and `COMPANION_*`
  configuration.
- Reworked `/companion` into a searchable conversation workspace and wired the
  shared thread into the global slide-over, Production, Inbox, Copilot and
  Workforce pages.
- Added `tests/test_companion.py` and updated the companion component test.

Verification:

```text
Backend: 189 passed
Frontend: 42 passed in 12 files
Playwright: 5 passed
Frontend lint/typecheck/build: passed
Ruff check/format: passed
Alembic head: b9c0d1e2f3a4 (no new migration); alembic check clean
Anomaly model index aligned with the Layer 08 migration
```


## Layer 11 — Multi-provider LLM gateway (2026-12-16)

Implemented one tenant-scoped gateway for Copilot, AI Workforce and AI
Companion.

- Extended `app/llm/base.py` with operation types, error categories, model
  information, response timing/fallback metadata, cancellation and a streaming
  contract.
- Reworked the HTTP provider base for bounded retries, `Retry-After`, timeout
  normalization, status-to-category mapping and structured-output validation.
- Added streaming and base-URL support to OpenAI, Anthropic and Groq; kept
  Gemini as a supported adapter without streaming.
- Added provider allow-lists, output/temperature/timeout defaults, retry
  policy, key-rotation metadata and circuit-breaker state to
  `llm_provider_configs`.
- Added `llm_routing_policies` and expanded `llm_usage_events` with user,
  request type, duration, attempt, error category and fallback attribution.
- Rewrote `LLMGateway` for policy routing, opt-in fallback, sensitive-operation
  protection, circuit breaking, monthly token quotas, cancellation, streaming,
  usage summaries/events and central Prometheus metrics.
- Added `/ai/models`, `/ai/providers/{id}/rotate-key`, routing-policy CRUD and
  `/ai/usage/events`; extended provider create/update.
- Passed the authenticated user and operation through Copilot, agents and
  Companion so usage attribution is complete.
- Extended the Settings AI panel with provider create/edit/delete, capability
  defaults, retry policy, monthly limits, cost rates, routing policies, usage
  and recent gateway events.
- Added migration `c1d2e3f4a5b6` and `tests/test_llm_gateway.py`.
- Made the global permission catalogue insert idempotent so concurrent first
  registrations cannot fail on a duplicate permission code.

Verification:

```text
Backend: 197 passed
Frontend: 42 passed in 12 files
Playwright: 5 passed
Frontend build/typecheck: passed
Ruff check/format: passed
Alembic head: c1d2e3f4a5b6; alembic check clean
```

## Layer 12 — Organizational memory engine (2026-12-16)

Implemented a tenant-scoped organizational memory store that records what the
organization knows, how it was verified and how it changed over time.

- Added `memory_records`, `memory_chunks`, `memory_versions`, `memory_feedback`
  and `memory_learning_events` with migration `25498d2347d0`.
- Added controlled memory types, access scopes, verification statuses, feedback
  types, learning event types and search modes.
- Added deterministic local embeddings with chunking, SHA-256 content hashing,
  source idempotency and duplicate linking.
- Added keyword, semantic and hybrid search with citations, verification and
  recency ranking.
- Added append-only feedback and immutable version snapshots. Corrections create
  a new version and verify the record; outdated/incorrect feedback changes the
  verification status.
- Added ingestion from documents, tasks, Copilot investigations, workflow runs,
  knowledge records and connected records, plus authenticated file upload.
- Integrated memory into Copilot evidence, Companion context and the AI
  Workforce `search_memory` tool. Retention now covers `memory_records`.
- Added the `/memory` workspace page for search, add, document ingest, detail,
  versions, feedback and deletion.
- Added `tests/test_memory.py` and `frontend/src/pages/memory.test.tsx`.

Verification:

```text
Backend: 202 passed
Frontend: 44 passed in 13 files
Playwright: 5 passed
Frontend lint/typecheck/build: passed
Ruff check/format: passed
Alembic head: 25498d2347d0; downgrade/upgrade round trip passed
```

## Layer 13 — Production intelligence (2026-12-16)

Implemented tenant-scoped production analytics, monitoring, alerts and reports
over existing industrial telemetry and ML findings.

- Added `production_targets`, `downtime_events`, `industrial_alerts`,
  `industrial_alert_rules` and `production_reports` with migration
  `305df85840d1`.
- Added `ProductionIntelligenceService` for dashboard KPIs, line and machine
  monitoring, trends, data health, target-vs-actual, downtime, alert evaluation,
  alert lifecycle, maintenance tasks, Copilot links and reports.
- Output is computed from mapped production-count tags with an explicit
  baseline; missing, stale and bad-quality readings are reported as such.
  Utilization is `unavailable` without reliable downtime events. OEE is not
  fabricated.
- Added threshold/range/change/data-quality rules, ML-finding alerts, stale-tag
  alerts and operational rules with deduplication.
- Added `production.read` and `production.manage`, route authorization, router
  wiring and the `production-alert-evaluate` cron task.
- Replaced the `/production` page with a live production intelligence surface:
  KPI strip, SVG trend, line performance, machine readings, alert actions, data
  health, reports and targets. Added the typed client
  `frontend/src/lib/api/production.ts`.
- Added `tests/test_production.py`, `frontend/src/lib/api/production.test.ts`,
  `frontend/src/pages/production.test.tsx` and `e2e/production.spec.ts`.
- Fixed the migration downgrade to drop tables directly because MySQL cannot
  drop FK-backed indexes. Fixed alert reads after mutation by refreshing the
  alert and made report payloads JSON-safe.

Verification:

```text
Backend: 205 passed
Frontend: 49 passed in 15 files
Playwright: 6 passed
Frontend lint/typecheck/build: passed
Ruff check/format: passed
Alembic head: 305df85840d1; Layer 13 downgrade/upgrade round trip passed
```


## Layer 14 — Humisense Mini (2026-12-16)

Implemented a floating, compact, actionable inbox available from every
workspace route.

- Added `schemas/mini.py`, `services/mini.py` and
  `api/v1/endpoints/mini.py` for a compact summary and actionable notification
  feed. No migration is required.
- Added `source_group` filtering to the unified Inbox and extended
  `GET /inbox/poll` with source counts, status counts and the current employee.
- Added the Mini frontend: header with open/resolved counts and last update,
  relevant source filters, capped work list, actionable notifications, quick
  actions, compact AI companion input and settings.
- Quick actions use the existing audited Inbox assignment/resolve endpoints.
  AI answers use the Companion and task creation uses Companion handoff.
- Added per-user, per-organization preferences for default source, keyboard
  shortcut, badge visibility and collapsed/expanded state.
- Added `tests/test_mini.py`,
  `frontend/src/components/mini/mini-assistant.test.tsx` and
  `frontend/e2e/mini.spec.ts`.
- Set the Playwright test server's `REGISTRATION_IP_LIMIT` to 50 so the
  seven-test suite can register one tenant per test without tripping the
  production default of five per hour.

Verification:

```text
Backend: 208 passed
Frontend: 53 passed in 16 files
Playwright: 7 passed
Frontend lint/typecheck/build: passed
Ruff check/format: passed
Alembic head: 305df85840d1; no Layer 14 migration
```


## Layer 15 — Security, audit and production hardening (2026-12-16)

Hardened request, outbound-network, tool-execution and logging boundaries and
closed audit gaps.

- Added `RequestBodyLimitMiddleware` for declared and chunked request bodies.
- Added `PinnedHTTPTransport` and used it for connector and LLM calls; provider
  base URLs require HTTPS unless explicitly allowed for development.
- Validated workforce tool arguments against their JSON schema before dispatch.
- Scoped user validation through `UserRepository.get_for_member`.
- Bounded companion context references and LLM JSON schemas.
- Redacted credentials and tokens from console and JSON logs.
- Audited AI completions, connector tests and document downloads.
- Fixed the Layer 07 document-download route that read a non-existent
  `Document.current_version` attribute.
- Rejected insecure LLM HTTP and unencrypted SMTP in production.
- Added `tests/test_layer15_hardening.py` and production config tests.

Verification:

```text
Backend: 219 passed
Frontend: 53 passed in 16 files
Playwright: 7 passed
Frontend lint/typecheck/build: passed
Ruff check/format: passed
pip-audit: no known vulnerabilities
npm audit --omit=dev: 0 vulnerabilities
Alembic head: 305df85840d1; no Layer 15 migration
```

## Layer 16 — cPanel production deployment (2026-12-17)

Packaged and locally verified the cPanel deployment. A real cPanel deployment
was not possible because no host, domain or MySQL instance was available; the
layer remains blocked against its production definition of done.

- Added `deploy/cpanel/audit_host.py` for Python, Passenger, ASGI adapter,
  MySQL, grants, charset, static root, cron, outbound TLS, SSL, resources,
  storage and WebSocket compatibility.
- Added `deploy/cpanel/check_env.py` to validate production settings and secret
  file permissions without printing secrets.
- Added `LifespanASGIMiddleware` and wrapped `app.main:app` in
  `passenger_wsgi.py` so FastAPI lifespan runs once per Passenger process.
- Added MySQL `GET_LOCK` task locking and retry/attempt recording; added the
  idempotent `sync-permissions` task.
- Added `run_task.sh`, `cron.example` and `site.env.example` for the complete
  cron schedule with `flock`, retries and log rotation.
- Added frontend build, release, backup, restore and rollback scripts plus the
  SPA/cache `public_html.htaccess`.
- Added `smoke_test.py` for public health, authenticated application flows,
  work-item CRUD, cron and log checks.
- Added `docs/LAYER_16_CPANEL_DEPLOYMENT.md`,
  `docs/LAYER_16_DEPLOYMENT_REPORT.md`, updated `docs/DEPLOYMENT_CPANEL.md`,
  `docs/DEPLOYMENT.md`, `docs/SECURITY.md` and `docs/KNOWN_LIMITATIONS.md`.
- Added `tests/test_layer16_cpanel.py`.

Verification:

```text
Backend: 222 passed
Frontend: 53 passed in 16 files
Playwright: 7 passed
Frontend lint/typecheck/build: passed
Ruff check passed; Layer 16 files formatted
Alembic head: 305df85840d1; drift clean
Local authenticated smoke: 15 pass, 2 skipped
Cron wrapper: db-check and sync-permissions passed; flock overlap skipped
Actual cPanel deployment: BLOCKED — no host available
```
