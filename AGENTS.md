# Repository memory

Humisense Brain — industrial AI operating system. Modular monolith.

## Layout

- `backend/` FastAPI app; `frontend/` React Vite app; `docs/` architecture,
  deployment and security.
- Backend layering: `api → services → repositories → models`; `core`, `schemas`,
  `security` are shared. Capability packages: `connectors`, `intelligence`,
  `llm`, `ml`, `agents`, `workflows`, `memory`, `tasks`.
- Frontend: `src/lib/api` typed client, `src/providers` Query/Theme,
  `src/components/ui` shadcn primitives, `src/pages` routed pages.

## Commands

```bash
docker compose up -d mysql
cd backend && .venv/bin/python -m pytest          # 160 tests, real MySQL
cd backend && .venv/bin/ruff check .
cd backend && .venv/bin/alembic upgrade head
cd frontend && npm test                           # 31 tests
cd frontend && npx playwright test                # 3 browser E2E tests
cd frontend && npm run build
```

## Conventions and gotchas

- Settings live only in `app/core/config.py`; `backend/.env` is local and
  gitignored. `SECRET_KEY` is required (32+ chars). `DATABASE_URL` must be
  `mysql+aiomysql://`.
- `CORS_ORIGINS` / `ALLOWED_HOSTS` are `Annotated[list[str], NoDecode]` with a
  CSV/JSON validator. Keep it that way or pydantic-settings errors on dotenv.
- MySQL 8 uses `caching_sha2_password`: `pymysql[rsa]` (cryptography) is
  required. Async SQLAlchemy requires `sqlalchemy[asyncio]` (greenlet).
- Tests use a real MySQL schema (`humisense_test`), run Alembic automatically,
  and delete all registered tables between tests. Override with
  `TEST_DATABASE_URL`. The suite is 160 backend + 31 frontend + 3 Playwright
  tests. Playwright starts both servers and clears the local `register-ip`
  rate-limit bucket before each run.
- MySQL cannot drop an index that backs a foreign key; the Layer 02 migration
  disables FK checks while dropping tables during downgrade.
- Tenant IDs are never read from headers. Data routes use `PrincipalDep`
  (verified bearer JWT) and pass `Principal.organization_id` to services and
  repositories; every repository call requires it.
- Layer 02 adds 25 core entities across `models/{identity,people,integration,
  work,collaboration,industrial,operations}.py`. Repositories hide soft-deleted
  rows automatically. Migration head is `a1b2c3d4e5f6` (Layer 05B tenant
  security).
- Email is globally unique (`uq_users_email`); a user has a home organization
  and joins others through `organization_memberships`. Do not reintroduce
  per-organization duplicate identities.
- Authentication is implemented: `models/auth.py`, `models/membership.py`,
  `services/auth.py`, `services/permissions.py`, `security/csrf.py`,
  `security/authorization.py`, `api/v1/endpoints/{auth,organizations}.py`.
  Access tokens carry `sid`; `get_principal` validates the server-side session,
  revocation list and active membership, then resolves permissions from the
  database. Refresh tokens are hashed, rotated, and family-revoked on reuse.
  Refresh/logout require the CSRF double-submit header.
- Authorization is permission-based via the central route map in
  `security/authorization.py`. Organization routes declare fine-grained
  `require_permission(...)` dependencies. Do not trust roles from tokens or
  headers; roles live in `user_roles`.
- Frontend auth: `providers/auth-provider.tsx`, `components/auth/require-auth.tsx`,
  `pages/{login,register}.tsx`, `lib/api/auth.ts`. Access tokens are in memory
  only; refresh tokens are HttpOnly cookies. All workspace routes are guarded.
- Layer 04 adds `models/ingestion.py` (`ConnectorRun`, `ConnectorDelivery`,
  `ConnectorQuarantine`) and extends `Connector` with encrypted credentials,
  webhook key/secret, health and failure counters.
- Connector framework: `app/connectors/base.py` defines the stateless
  `ConnectorDefinition` contract and `ConnectorRegistry`; `bootstrap.py`
  registers one adapter per `ConnectorType`. CSV and signed webhooks are
  operational. Email polling and Canary Labs (Views Read API 21.4) are also
  operational. Teams, Slack, WhatsApp Business, ERP, CRM, custom manufacturing,
  REST, OPC-UA, MQTT and generic sources are prepared interfaces that return
  `501`.
- Credentials use `app/security/credentials.py` (Fernet, key derived from
  `CONNECTOR_ENCRYPTION_KEY` or `SECRET_KEY`). Never return credentials or
  webhook secrets from a schema. `ConnectorRead` exposes only `has_*` flags.
- Ingestion is shared: normalize → validate → delivery idempotency → source
  event → optional work item. Invalid records are quarantined; transient
  failures back off exponentially. Cron task `connector-retry` replays due
  deliveries.
- The public webhook path is `/api/v1/webhooks/{webhook_key}`. It is
  intentionally unauthenticated but requires an HMAC-SHA256 signature over the
  raw body and a timestamp within the connector's tolerance. Do not add tenant
  headers to it.
- CSV uploads require `python-multipart`; they enforce media type, active
  connector state, row/byte limits and connector field mapping.
- Frontend connector client lives in `src/lib/api/connectors.ts`; the settings
  Connections tab reads tenant-scoped `/connectors` data. There is no
  frontend demo fallback.
- Services validate referenced foreign keys against the caller's organization
  before writing. Keep that check when adding new relations.
- Pass injected `Settings` into every service that accepts it
  (`DocumentService`, `IntegrationService`, `ConnectorService`, ingestion and
  Canary services). They fall back to `get_settings()`, which needs the
  environment and otherwise makes routes return 500 in local test runs.
- The TruffleHog job compares an explicit base and head. On `push` it must use
  `github.event.before` / `github.event.after`; using the default branch as the
  base on `main` makes the two identical and the action fails.
- Auth endpoints are public only for register/login/refresh/invitation accept/
  password reset/email verification. Never add fake auth or trust a client
  tenant/role header; use `PrincipalDep` and permissions.
- Frontend API base URL is `VITE_API_BASE_URL` (default `/api/v1`); Vite proxies
  `/api` to port 8000 in development. `npm run build` runs `tsc -b` first.
- The console shell lives in `src/components/layout` and `src/components/shell`;
  routes are `/`, `/inbox`, `/production`, `/copilot`, `/workforce`,
  `/companion`, `/documents`, `/operations`, `/canary`, `/connectors`,
  `/settings`;
  `/login` and `/register` are public. Domain screens render empty states when
  the API has no records; there are no demo fixtures. Companion and copilot
  calls use the authenticated `/ai/complete` endpoint. Never add an organization
  header or fake sign-in.
- `Makefile` targets wrap the common workflows (`make help`).
- cPanel deployment uses `backend/passenger_wsgi.py` with `a2wsgi`.

## Layer 05B tenant security

- Migration `a1b2c3d4e5f6` adds tenant SMTP/sender/branding columns and
  `webauthn_credentials` / `webauthn_challenges`. Its downgrade drops the two
  tables directly and then the organization columns; do not add explicit index
  drops for FK-backed indexes.
- Passkeys: `services/passkeys.py`, `repositories/security.py`,
  `/auth/passkeys/*`. Challenges are one-time, purpose-bound and expire after
  five minutes. Registration and deletion require the current password.
- Step-up: `security/tokens.create_step_up_token`, `require_step_up`, and
  `POST /auth/step-up`. Tokens are bound to user, organization and session.
  Platform lifecycle and tenant SMTP changes require `X-Step-Up-Token`.
- Tenant email: `PUT /organizations/current/email` (step-up), outbox list/stats/
  retry endpoints, `EmailService` per-organization SMTP via
  `SensitiveDataCipher`. SMTP passwords are never returned.
- Frontend: `pages/settings.tsx` tabs for security (MFA, passkeys, sessions),
  email/branding and platform; `lib/passkeys.ts` handles WebAuthn base64url
  conversion; `lib/api/platform.ts` handles lifecycle transitions.
- Route-level code splitting is in `App.tsx`; keep new pages lazy-loaded.

## Layer 05A security and email

- Migration `2645bbcf9557` adds `user_mfa`, `mfa_recovery_codes`,
  `rate_limit_buckets`, `email_outbox`, `email_delivery_logs`,
  `security_events`, `organization_lifecycle_events`, user lock columns,
  organization `status`/`archived_at`/`mfa_required`, and token
  `organization_id`/`action`. Downgrade drops the new tables directly; do not
  add `drop_index` for an index that backs a foreign key.
- `get_principal` enforces organization `mfa_required` and allows only
  `/auth/me`, `/auth/logout*`, `/auth/mfa/*`, and `GET /organizations/current`
  until enrollment. Do not weaken this gate.
- MFA secrets use `SensitiveDataCipher` domain `mfa-secret`; recovery codes are
  Argon2id hashes. Challenges are one-time via `revoked_access_tokens` and
  `MfaService.verify_challenge`.
- Credential endpoints use `RateLimiter` with MySQL buckets. Failed logins set
  `users.locked_until` with capped backoff. `POST /organizations/current/members/
  {id}/unlock` clears it.
- Email is written to `email_outbox` in the same transaction as the token or
  invitation. Cron `python -m app.tasks.cli run email-outbox` delivers with
  retry; do not send mail inline from a route.
- Platform administration is `users.is_superuser`, not a role. Routes are under
  `/api/v1/platform/organizations`; every transition writes audit, lifecycle
  and security events and revokes tenant sessions.
- Frontend: `components/settings/{members-panel,security-panel}.tsx`,
  `pages/mfa-enrollment.tsx`, `pages/{forgot-password,reset-password,
  verify-email,accept-invitation}.tsx`. `AuthSession.mfaEnrollmentRequired`
  gates the protected shell. Do not add fake auth or a tenant header.
- Docs: `docs/SECURITY.md`, `docs/DEPLOYMENT.md`, and
  `docs/LAYER_05A_SECURITY_REPORT.md`.


## Milestone 05A–05E audit notes

- `docs/MASTER_MILESTONE_AUDIT.md` is the historical status matrix. CSV,
  webhook, Canary (fixture-tested) and REST polling are operational; Email,
  Teams, Slack, WhatsApp, ERP, CRM, OPC-UA, MQTT, custom and other connectors
  are still prepared interfaces.
- Canary is implemented in `app/connectors/canary_connector.py` against the
  documented Views Read API and fixture-tested. The full discovery, mapping,
  historical sync, live poll and quality pipeline is verified with the
  simulated adapter. Live customer historian verification is still BLOCKED;
  keep real endpoints out of the "verified live" category until tested.
- Approval requests cannot be decided by their requester. Preserve this
  separation-of-duties check.
- The Inbox now persists work items and approval decisions through the API.
  Do not reintroduce local-only mutations that present as successful.
- Cross-tab logout uses `BroadcastChannel` and never broadcasts tokens.
- CI lives in `.github/workflows/ci.yml`; it requires MySQL, migration round
  trip, backend/frontend tests, typecheck, build, dependency audits and
  TruffleHog.
- Layer 05F completed connector management, connector detail, documents,
  knowledge, people/departments, task comments and audit UI. The REST adapter
  validates every URL and redirect against private/link-local/metadata ranges;
  `CONNECTOR_ALLOW_PRIVATE_NETWORKS` must stay false on public hosts.
- Demo data is seeded by `python -m app.tasks.cli seed-demo` (idempotent,
  production-guarded, every record labelled SIMULATED). Do not seed it in
  production.
- Remaining P0 work: real Canary verification, real cPanel deployment/restore
  drill, and live vendor adapters for the remaining prepared connectors.


## Layer 06 production readiness

- Migration head is `d1a2b3c4d5e6` (Layer 05 Canary). The Layer 06 migration
  `ca893d55544a` downgrade drops tables directly; do not add `drop_index` for
  FK-backed indexes.
- Audit verification recomputes every event hash from persisted fields. Audit
  timestamps are whole-second and strictly increasing per organization. Do not
  change either rule without updating `AuditService.verify_chain`.
- `tests/test_layer06_platform.py` covers telemetry aggregation, AI provider
  tenant isolation, agents, workflows, ML, retention, alerts and audit tamper
  detection.
- Frontend has no runtime demo data file. Domain types live in
  `src/lib/domain-types.ts`. Keep new screens on typed API clients and empty
  states.
- `docs/LAYER_06_PRODUCTION_READINESS.md` records the implementation and
  verification commands.


## Layer 05 Canary integration

- Migration `d1a2b3c4d5e6` adds `canary_assets`, `canary_tags`,
  `canary_sync_states`, `canary_health_records`, `canary_live_sessions` and
  `canary_mapping_events`. Readings go to `sensor_readings`; the unique source
  identity is `(organization_id, tag_id, source, source_reading_id)`.
- Adapter files: `connectors/canary_contract.py` (models, timestamp parsing,
  quality), `canary_connector.py` (real Read API), `canary_simulated.py`
  (deterministic dev-only). `bootstrap.py` registers both under the `CANARY`
  connector type.
- Service: `services/canary.py`. Repositories: `repositories/canary.py`.
  Routes: `api/v1/endpoints/canary.py`. Schemas: `schemas/canary.py`.
- `CanaryConnectorConfig` has `extra="forbid"`. The simulated config extends it
  and must be used for simulated contexts; otherwise scenario fields fail
  validation.
- The service always takes `organization_id` from the authenticated principal.
  Mapping validates machine and production line against the same organization.
- Quality semantics: missing/`No Data` points are counted and skipped, never
  stored as zero. `BAD` and `UNCERTAIN` are stored with the source code and
  description. Unknown codes stay `UNKNOWN`.
- Freshness uses the source timestamp and per-tag thresholds, not ingestion time.
- The sync lock is per connection with an expiry; a second run returns 409.
  Sync failures persist the run, state and connector error, then return a
  failed `CanarySyncRead` instead of rolling the transaction back.
- `bootstrap` keeps the real adapter read-only. Do not add historian writes.
- Simulated adapter is rejected when `ENVIRONMENT=production`.
- Frontend: `pages/canary.tsx`, `lib/api/canary.ts`, `/canary` route and System
  navigation entry. It renders empty states and never fabricates data.
- Seed local demo with `python -m app.tasks.cli seed-demo` then
  `python -m app.tasks.cli seed-canary --scenario mixed --history-hours 6`.
- Cron jobs: `canary-sync` every five minutes, `canary-live-poll` every minute.
- Docs: `docs/CANARY_INTEGRATION.md`.

## Layer 06 ML intelligence

- `app/ml` is the real engine: organization-scoped adapter, assessment,
  suitability gates, features, robust z-score/EWMA/Isolation Forest, seasonal
  naive/Holt-Winters forecasting, PSI/KS drift, findings, registry, queued
  training and checksum-verified artifacts.
- Never accept tenant IDs from headers or query parameters. Resolve machine and
  tag filters inside the tenant scope.
- Findings are advisory. Preserve evidence, confidence notes, limitations and
  synthetic labels. Feedback never silently retrains or promotes a model.
- Classifiers are gated: return `not_trained` with no probability until the
  labelled-data floor is met.
- Training runs in the `ml-training` cron task, not in HTTP requests. Artifacts
  live under `ML_ARTIFACT_PATH` outside the web root and are SHA-256 verified.
- Frontend route `/ml`; typed client in `src/lib/api/ai.ts`. Do not show
  synthetic data without the `SYNTHETIC` label.

## Layer 07 Industrial Copilot

- `app/copilot` is the grounded reasoning module: `intent.py`, `evidence.py`,
  `analysis.py`, `reasoning.py`, `contracts.py`, `conversations.py` and
  `actions.py`. Routes live in `api/v1/endpoints/copilot.py`.
- Every evidence query is organization-scoped from the verified session. Never
  accept tenant IDs from headers. Cross-tenant IDs must return `404`.
- Evidence records carry `evidence_id`, provenance, quality, synthetic flag and
  limitations. Missing sources return `no_data`/`unavailable`, never invented
  readings.
- Python computes facts and calculations before the LLM runs. The LLM may only
  synthesize narrative, hypotheses and checks; output evidence IDs are filtered
  against the retrieved set. The deterministic fallback must work without an LLM.
- Document text is untrusted evidence. Prompt injection inside a document must
  never be followed.
- Copilot actions are drafts. Submission creates a task and an existing approval.
  Self-approval is refused; editing a submitted action cancels the old approval.
  External email/Teams delivery is intentionally unsupported until a connector
  is configured.
- Gemini is supported via `GEMINI_API_KEY`/`GEMINI_MODEL`. Send the key in the
  `x-goog-api-key` header, never in a URL query string.
- Frontend: `pages/copilot.tsx`, `components/copilot/*`, `lib/api/copilot.ts`.
  Use typed clients and empty/error states; do not add demo fallbacks.
- Migration `f3c4d5e6a7b8`; focused tests in `tests/test_copilot.py`; docs in
  `docs/LAYER_07_INDUSTRIAL_COPILOT.md`.

## Layer 08 Unified Inbox

- Migration head is `a8b9c0d1e2f3`. It adds `work_items.created_by_user_id`,
  `resolved_at`, `resolved_by_user_id`, `anomalies.assigned_employee_id`,
  `anomalies.priority` and `inbox_comments`. Downgrade drops the new table and
  columns directly; do not add explicit index drops for FK-backed indexes.
- The inbox is a read model, not a second work store. It aggregates `WorkItem`
  (with its linked `Task`), standalone `Task`, `Anomaly`, unlinked `Document`
  and `CopilotInvestigation`. Never copy those records into an inbox table.
- Routes live in `api/v1/endpoints/inbox.py`; service in
  `services/inbox.py`; schemas in `schemas/inbox.py`; repositories in
  `repositories/{work,collaboration,operations,people,identity}.py`.
- Read routes require `work.read`; writes require `work.write`. Approval
  decisions stay on `/approvals/{id}/decision` with `approval.decide` and the
  existing separation-of-duties check. Anomaly cards also require
  `industrial.read`; investigation cards require `copilot.read` or
  `copilot.manage`, and non-managers see only their own investigations.
- Every inbox mutation resolves the owning entity inside the tenant, writes an
  audit event and never trusts a tenant header. Cross-tenant IDs return `404`.
- `my_tasks` resolves the authenticated user's employee record. `needs_attention`
  covers high/urgent priority, overdue items, blocked/failed/employee-required
  work, pending approvals and unassigned new work.
- Comments on a linked task use `task_comments`; other items use
  `inbox_comments`. Detail merges both streams.
- Notifications use `entity_type="inbox_item"` and
  `entity_id="{item_type}:{item_id}"`. Dedupe keys prevent repeated overdue and
  creation notifications. Cron task `inbox-overdue` is notification-only.
- Frontend: `pages/inbox.tsx`, `lib/api/inbox.ts`,
  `lib/hooks/use-inbox.ts`. The sidebar badge polls `/inbox/poll`; do not
  hardcode counts. Notification links deep-link to
  `/inbox?item={item_type}:{item_id}`.
- Tests: `backend/tests/test_inbox.py`, `frontend/src/lib/api/inbox.test.ts`
  and the App shell test. Docs: `docs/LAYER_08_UNIFIED_INBOX.md`.
