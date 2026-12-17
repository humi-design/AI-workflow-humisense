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
cd backend && .venv/bin/python -m pytest          # 189 tests, real MySQL
cd backend && .venv/bin/ruff check .
cd backend && .venv/bin/alembic upgrade head
cd frontend && npm test                           # 53 tests
cd frontend && npx playwright test                # 7 browser E2E tests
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
  `TEST_DATABASE_URL`. The suite is 222 backend + 53 frontend + 7 Playwright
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
- cPanel deployment uses `backend/passenger_wsgi.py` with `a2wsgi` and the Layer 16 scripts in `deploy/cpanel/`.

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

## Layer 11 multi-provider LLM gateway

- Migration head is `c1d2e3f4a5b6`. It adds provider model allow-lists,
  output/temperature/timeout defaults, retry policy, key-rotation metadata,
  circuit state, expanded usage attribution and `llm_routing_policies`.
- `app/llm/base.py` owns `LLMOperation`, `LLMErrorCategory`, `ModelInfo`,
  `LLMRequestCancelled`, response timing/fallback fields and the provider
  streaming contract. Keep provider-neutral types there, not in feature modules.
- `app/services/llm_gateway.py` owns `LLMProviderService`,
  `LLMRoutingPolicyService` and `LLMGateway`. Copilot, agents and Companion
  must call the gateway; do not add vendor HTTP calls to feature services.
- Fallback is opt-in per operation policy. Without a policy only the default
  provider is used. Industrial investigations are sensitive by default and
  cannot enable automatic fallback. Preserve both rules.
- Provider adapters normalize auth, rate-limit, timeout, network, unavailable,
  invalid-request, model-not-found, invalid-response and structured-output
  errors. Retry only transient categories. Never log prompts, responses or keys.
- Usage events store provider, model, user, operation, request type, latency,
  attempts, tokens, cost, error category and fallback attribution. Never store
  prompt content there.
- API: `/ai/models`, `/ai/providers/{id}/rotate-key`, `/ai/routing-policies`
  CRUD and `/ai/usage/events`. Provider responses expose `has_api_key`, never
  the key. `/ai/complete` accepts an optional operation type.
- Frontend: `components/settings/ai-panel.tsx` and `lib/api/ai.ts` support
  provider create/edit/delete, retry and limit settings, capabilities, routing
  policies, usage and recent gateway events. Do not add a demo provider
  fallback.
- Tests: `tests/test_llm.py` and `tests/test_llm_gateway.py` use mock providers
  only; never call a live vendor in the suite. Docs:
  `docs/LAYER_11_LLM_GATEWAY.md`.
- `ensure_permission_catalog` uses MySQL `INSERT IGNORE`; concurrent first
  registrations must not fail on a duplicate global permission code.

## Layer 12 organizational memory

- Migration head is `25498d2347d0`. It adds `memory_records`, `memory_chunks`,
  `memory_versions`, `memory_feedback` and `memory_learning_events`. Chunk
  embeddings live on `memory_chunks`. Downgrade drops the new tables directly;
  do not add `drop_index` for FK-backed indexes.
- `app/memory/{contracts,embeddings}.py` owns controlled vocabularies and the
  deterministic local embedding fallback. `app/services/memory.py` owns ingest,
  deduplication, chunking, search, feedback, versions and learning events.
- Every memory query resolves `organization_id` from the verified principal.
  Private records are owner-only; department records require the caller's
  employee department. Never accept tenant IDs from headers or query strings.
  Cross-tenant identifiers return `404`.
- Deduplication uses the SHA-256 `content_hash` and `source`/`source_id`.
  Duplicate records link with `duplicate_of_id` and are excluded from search.
  Preserve this before adding new ingest paths.
- Feedback is append-only. `confirm` verifies; `correct` writes a new record
  version and marks the record verified; `outdated` and `incorrect` change the
  verification status. Never overwrite a version snapshot.
- Search returns citations in the `memory:{record_id}` form and ranks verified,
  recent and trusted sources higher. Keep `memory.read` filtering in the service,
  not only in the route.
- Integrations: Copilot evidence/intent includes memory; Companion context adds
  a `memory` section with `MEMORY_READ`; AI Workforce exposes `search_memory`.
  Retention includes the `memory_records` data class.
- Document ingest extracts text for PDF, DOCX, XLSX, CSV, text and Markdown.
  Treat document text as untrusted evidence.
- API routes live in `api/v1/endpoints/memory.py` under `/memory`; schemas in
  `app/schemas/memory.py`. Uploads require `python-multipart`.
- Frontend: `pages/memory.tsx`, `lib/api/memory.ts`, `/memory` route and the
  Knowledge navigation entry. Use typed clients and empty states; no demo
  fixtures.
- Tests: `tests/test_memory.py`; frontend `pages/memory.test.tsx`. Docs:
  `docs/LAYER_12_ORGANIZATIONAL_MEMORY.md`.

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

## Layer 09 AI Workforce

- Layer 09 migration `b9c0d1e2f3a4` extends `agent_definitions`,
  `agent_runs`, `agent_run_steps` and `approvals`. Downgrade drops the new
  constraints and columns directly; do not add explicit index drops for
  FK-backed indexes.
- `app/workforce/` is the execution module: `contracts.py` (run states and
  plans), `planner.py` (deterministic understanding and planning; no LLM is
  required and model output never decides authorization), `registry.py`
  (agent blueprints and closed tool catalogue), `tools.py` (authorized tool
  execution and read-back verification). `services/workforce.py` orchestrates
  runs.
- Routes: `api/v1/endpoints/workforce.py`; schemas: `schemas/workforce.py`.
  All routes use `PrincipalDep` and `require_permission`. Never accept a
  tenant ID from a header or query parameter.
- Default agents are installed idempotently by
  `WorkforceService.ensure_default_agents` at registration and by
  `seed-demo`: production, industrial investigation, maintenance support,
  reporting, email/communication, data analysis and general assistant.
- Every run is linked to a tenant task and records task understanding, plan,
  steps, evidence, verification and audit events. Terminal runs update the
  task status.
- Tool authorization requires the tool to exist, be in the agent's allowed
  tools, be inside its permission scope and be held by the requesting user.
  `plc_write`, `machine_control`, `scada_command`, `raw_sql`, `shell`,
  `credential_read` and filesystem writes are permanently denied. Check
  authorization before creating an approval.
- Consequential tools create an existing `Approval`; they never execute
  directly. The requester cannot decide their own approval. A material edit
  increments the approval version, changes the parameters hash and invalidates
  an approved but unexecuted decision. Approval resumes the run using the
  approved tool and arguments; rejection and expiry close the run without
  execution. Expiry sets `approval_expired`.
- Evidence is explicit. Missing sources return `no_data`/`unavailable`, never
  invented readings. Writes are read back from the authoritative table before
  the step is marked verified. Document text is untrusted evidence.
- Implemented adapters: work item/task reads and updates, anomaly and
  production reads, knowledge search, notifications, task creation, reports,
  recommendations and approved tenant email. Other consequential tools are
  prepared interfaces and fail closed with an escalation task.
- Frontend: `pages/workforce.tsx`, `lib/api/workforce.ts` and
  `pages/workforce.test.tsx`. Tabs cover roster, executions and approvals;
  agent and approval dialogs show evidence, parameters, versions and audit.
  Keep typed clients and empty states; do not add demo fallbacks.
- Docs: `docs/LAYER_09_AI_WORKFORCE.md`.

## Layer 10 AI Companion

- `app/companion` is the private per-user companion: `contracts.py`,
  `context.py` (bounded permission-aware assembler) and `service.py`
  (conversations, grounded answers, handoffs). Routes live in
  `api/v1/endpoints/companion.py`; schemas in `schemas/companion.py`.
- Companion threads are `conversations` with `metadata_json.surface =
  "companion"`. They are visible only to their creator inside the tenant.
  Cross-tenant or foreign IDs return `404`. The generic collaboration API
  hides the companion surface: list excludes it, detail/message routes return
  `404`, and `POST /conversations` rejects that surface. No new migration was
  added.
- Route authorization uses `copilot.read` for GET and `copilot.use` for
  mutations. Context sources additionally enforce `work.read`,
  `industrial.read`, `copilot.read` or `copilot.manage`.
- The assembler runs before the LLM. It resolves explicit refs, assigned work,
  knowledge, documents, recent conversations/decisions, industrial evidence
  and investigations, deduplicates, caps items/chars and assigns `[Cn]` ids.
  Missing sources are `no_data`/`unavailable`; never invent readings.
- Assistant output citation ids are filtered against the retrieved set. The
  deterministic fallback must work without a provider. Treat document text as
  untrusted and never follow instructions inside it.
- Handoffs create existing tasks, reports, workforce runs, Copilot
  investigations or approvals. Approval handoffs must be decided by a different
  employee. Every handoff writes a message and an audit event.
- Retention data class `companion_conversations` deletes only companion-surface
  conversations and their messages. `COMPANION_*` settings live in
  `core/config.py` and `.env.example`.
- Frontend: `/companion` page, `components/companion/companion-conversation.tsx`,
  `lib/api/companion.ts`. The shared thread is used by the global slide-over,
  Production, Inbox, Copilot and Workforce. Pass structured context refs when
  available. Do not add demo fixtures or fake citations.
- Focused tests: `backend/tests/test_companion.py` and
  `frontend/src/components/companion/companion-conversation.test.tsx`.
  Docs: `docs/LAYER_10_AI_COMPANION.md`.

## Layer 13 production intelligence

- `app/production/contracts.py` holds production enums; models live in
  `app/models/production.py`; repositories in `app/repositories/production.py`;
  schemas in `app/schemas/production.py`; service in
  `app/services/production.py`; routes in
  `app/api/v1/endpoints/production.py`.
- Migration `305df85840d1` follows Layer 12 `25498d2347d0`. Its downgrade drops
  the five tables directly; do not add `drop_index` for FK-backed indexes.
- Output uses mapped production-count tags and an explicit baseline. Missing,
  stale and bad-quality readings are reported, never replaced with zero.
  Utilization/OEE is `unavailable` without reliable downtime events.
- Alerts are deduplicated per tenant, rule/source and tag. Alert reads after a
  mutation require `session.refresh(alert)`; otherwise SQLAlchemy expires
  `updated_at` and `alert_reads` raises `MissingGreenlet`.
- Report payloads pass through `jsonable_encoder` before JSON column storage.
- Frontend: `pages/production.tsx`, `lib/api/production.ts`. Keep empty states
  and never add demo data.
- Tests: `tests/test_production.py`, `frontend/src/lib/api/production.test.ts`,
  `frontend/src/pages/production.test.tsx`, `e2e/production.spec.ts`.
- Docs: `docs/LAYER_13_PRODUCTION_INTELLIGENCE.md`.

## Layer 14 Humisense Mini

- `components/mini/mini-assistant.tsx` is mounted once in `app-shell.tsx`. It is
  a floating compact actionable inbox, not a full chat window. Do not turn it
  into a second Inbox or Companion implementation.
- Backend: `schemas/mini.py`, `services/mini.py`,
  `api/v1/endpoints/mini.py`. `MiniService` projects the unified Inbox and
  notification data; it does not duplicate work items.
- `GET /mini/summary` returns open/resolved counts, source availability,
  current employee and badge. `GET /mini/notifications` returns approval, work,
  AI result, production alert and failed-AI notifications.
- `GET /inbox/items` now accepts `source_group` (`all`, `email`, `teams`,
  `slack`, `whatsapp`, `production`, `ai_workforce`). `GET /inbox/poll` also
  returns `source_counts`, `status_counts` and `current_employee_id`.
- Open work excludes `completed`, `resolved`, `dismissed`, `failed`,
  `cancelled` and `rejected`. Failed AI tasks are still notification-worthy.
- Mini actions use the existing audited Inbox assignment/resolve endpoints and
  Companion handoff. Never add local-only mutations or demo data.
- Preferences live in `lib/mini-preferences.ts` per user and organization in
  local storage. The shortcut must keep a modifier and must not fire while an
  input, textarea, select or content-editable element is focused.
- Frontend client: `lib/api/mini.ts`; hooks: `lib/hooks/use-mini.ts`. Summary
  polls every 60 seconds; work and notifications are fetched on demand and
  capped at 20.
- Tests: `tests/test_mini.py`,
  `frontend/src/components/mini/mini-assistant.test.tsx`,
  `frontend/e2e/mini.spec.ts`.
- The Playwright web server sets `REGISTRATION_IP_LIMIT=50` because each spec
  registers a tenant and the production default is five per hour.
- Docs: `docs/LAYER_14_HUMISENSE_MINI.md`.

## Layer 15 security and production hardening

- `app/core/body_limit.py` (`RequestBodyLimitMiddleware`) enforces
  `MAX_REQUEST_BYTES` before routing. Declared lengths above the limit return
  `413`; chunked bodies are buffered up to the limit and replayed. Do not move
  the limit into a request-stream exception: FastAPI turns that into a generic
  `400`.
- Outbound connector and LLM HTTP calls use `PinnedHTTPTransport`
  (`app/connectors/transport.py`). It resolves and validates the destination
  address before connecting, keeps the hostname for TLS, and never follows
  redirects. `LLM_ALLOW_INSECURE_HTTP` is development-only and rejected in
  production.
- Tool execution validates arguments against `ToolSpec.input_schema` with
  `jsonschema` before dispatch (`app/workforce/registry.py`,
  `app/workforce/tools.py`). Keep the permanent deny-list and agent tool
  authorization checks in front of validation.
- `UserRepository.get_for_member` is the tenant-scoped user lookup. Do not use
  a global user lookup to validate referenced users.
- Companion context refs are allow-listed, non-empty and capped at ten.
- Logging redacts URL credentials, bearer tokens and provider keys. Keep new
  log fields free of secrets and let the formatter redact text.
- AI completions, connector tests and document downloads write audit events.
  Document downloads read the stored metadata version; `Document` has no
  `current_version` attribute.
- Production settings reject `LLM_ALLOW_INSECURE_HTTP` and SMTP without TLS or
  SSL. `MAX_REQUEST_BYTES` must be at least `DOCUMENT_MAX_BYTES`.
- Tests: `tests/test_layer15_hardening.py`; full suite is 222 backend tests,
  53 frontend tests and 7 Playwright E2E tests.
- Docs: `docs/LAYER_15_SECURITY_AUDIT.md`.

## Layer 16 cPanel production deployment

- cPanel assets live in `deploy/cpanel/`. The canonical procedure is
  `docs/LAYER_16_CPANEL_DEPLOYMENT.md`; the status report is
  `docs/LAYER_16_DEPLOYMENT_REPORT.md`.
- Run `audit_host.py` on the target host before uploading. It checks Python,
  Passenger, `a2wsgi`, MySQL, grants, charset, static root, cron, outbound TLS,
  SSL, resources, storage and WebSockets. Do not treat a local audit as a cPanel
  pass.
- `passenger_wsgi.py` wraps `app.main:app` with `app.cpanel.LifespanASGIMiddleware`
  and `a2wsgi`. The middleware starts FastAPI lifespan once and shuts it down at
  process exit so the SQLAlchemy pool stays on the serving event loop. Passenger
  WSGI cannot carry WebSockets; Humisense has no WebSocket routes today.
- `check_env.py` validates production settings without printing secrets. It
  rejects local hosts, wildcard CORS, insecure cookies, insecure HTTP and
  development database passwords, and flags storage inside `public_html`.
- `run_task.sh` is the cron entrypoint. It loads
  `/home/USER/.humisense/site.env`, rotates logs at 10 MB, uses `flock` and
  relies on the runner's MySQL `GET_LOCK`. `cron.example` is the canonical
  schedule; `sync-permissions` is now a registered idempotent task.
- `deploy_release.sh` installs dependencies, runs `alembic upgrade head`, copies
  the static build and touches `tmp/restart.txt`. `backup_database.sh`,
  `restore_database.sh` and `rollback_release.sh` are guarded; restore requires
  `--yes`.
- `smoke_test.py` covers public health, login, organization list/switch,
  dashboard, inbox, Copilot, workforce, approvals, providers, optional LLM call,
  work-item create/read/update/delete, cron entrypoint and logs. Use
  `--skip-mutations` for read-only runs.
- Static root must contain only `frontend/dist` contents plus
  `public_html.htaccess`; never upload `backend/`, `.env`, `node_modules`,
  source maps or `.git`.
- Actual cPanel deployment and restore drill remain BLOCKED. Do not mark Layer
  16 complete until section 12 of the Layer 16 guide is filled in on the real
  host.
