# Architecture

## Purpose

Humisense Brain is the operating layer for industrial AI: it connects plant and
enterprise systems, turns signals into insight, coordinates agents and
workflows, and preserves organizational memory.

This document describes the platform architecture, the Layer 02 core data
foundation, the Layer 04 connector platform and the Layer 05A authentication and
multi-tenant security slice. `connectors` now has a shared
registry and ingestion pipeline plus operational CSV, signed-webhook and
Canary Views Read API adapters; `intelligence`, `ml`, `agents`, `workflows`
and `memory` remain contracts. The Canary adapter is fixture-tested and its
live historian verification is blocked until a customer endpoint is available.

## System context

```
┌──────────────────┐        HTTPS / JSON        ┌───────────────────────────┐
│  React console   │ ─────────────────────────▶ │  FastAPI modular monolith │
│  static build    │ ◀───────────────────────── │                           │
└──────────────────┘    X-Request-ID, errors    │  api → services → repos   │
                                                 │        │         │        │
┌──────────────────┐                             │        ▼         ▼        │
│ cron / cPanel    │ ── python -m app.tasks ───▶ │   intelligence  models    │
└──────────────────┘                             └──────────┬────────────────┘
                                                            │
                                                 ┌──────────▼──────────┐
                                                 │      MySQL 8        │
                                                 │  utf8mb4, InnoDB    │
                                                 └─────────────────────┘

External AI providers (OpenAI, Anthropic, Groq) and industrial connectors are
reached only through module contracts, never from routes.
```

The frontend and backend are separate deployables. They share only HTTP
contracts and the build-time API base URL.

## Modular monolith rules

1. One deployable API process. Modules are Python packages, not services.
2. Dependencies point inward: `api → services → repositories → models`.
   `core`, `schemas` and `security` may be imported by any layer.
3. Routes never contain SQL and repositories never contain HTTP concerns.
4. Cross-module calls go through a service or an explicit contract, never by
   importing another module's internals.
5. New capability modules (`agents`, `workflows`, …) may depend on `core`,
   `database`, `schemas`, `security` and `llm`, but not on `api`.

This keeps the door open for extracting a module into its own service later
without rewriting callers.

## Backend layout

| Path | Layer | Responsibility |
| --- | --- | --- |
| `app/api/v1` | Transport | Versioned routers, request dependencies |
| `app/core` | Cross-cutting | Settings, logging, errors, middleware |
| `app/schemas` | Contracts | Pydantic request/response models |
| `app/services` | Application | Orchestration and business rules |
| `app/repositories` | Persistence | Organization-scoped queries |
| `app/models` | Domain data | SQLAlchemy models and mixins |
| `app/database` | Infrastructure | Async engine, session factory, base |
| `app/security` | Cross-cutting | Argon2 hashing, JWT sessions, CSRF, permission map, explicit principal |
| `app/connectors` | Integration | Connector contracts, registry, adapters, config models |
| `app/intelligence` | Domain | Insight generation |
| `app/llm` | AI | Provider-neutral gateway |
| `app/ml` | Data science | Assessment, features, anomaly, forecasting, drift, findings, registry, training and inference |
| `app/agents` | AI | Agent specification and runtime |
| `app/workflows` | Orchestration | Durable multi-step execution |
| `app/memory` | Knowledge | Namespaced organizational memory |
| `app/tasks` | Operations | Cron jobs and task CLI |

## Request lifecycle

```
client
  → CORS
  → TrustedHost
  → RequestContextMiddleware   (validate/generate X-Request-ID, access log)
  → SecurityHeadersMiddleware
  → route dependency injection (settings, database, verified principal)
  → service → repository → MySQL
  → response
```

Error handling is registered globally in `app/core/errors.py`. The response
envelope is always:

```json
{"error": {"code": "...", "message": "...", "details": null, "request_id": "..."}}
```

Expected errors use `AppError` subclasses. Validation errors are normalized to
`422` without echoing raw input. Database driver errors become `503`. Unknown
exceptions become `500` and never leak stack traces, SQL or credentials.

## Startup and shutdown

`create_app()` in `app/application.py` is the composition root:

1. Load and validate settings.
2. Configure structured logging.
3. Create the async engine and session factory (no I/O yet).
4. Register middleware, exception handlers and the v1 router.
5. On lifespan startup, ping MySQL and log `database_connected` or
   `database_connection_failed`.
6. On shutdown, dispose the engine.

`DB_REQUIRE_ON_STARTUP=false` allows the process to start while MySQL is
temporarily unavailable; readiness then reports `503` until the dependency
recovers. Set it to `true` when the orchestrator should retry startup instead.

## Configuration

`app/core/config.py` is the single source of runtime configuration.

- `pydantic-settings` reads environment variables and `backend/.env`.
- Secrets use `SecretStr`; the database URL is logged with the password masked.
- MySQL is enforced: any other dialect or sync driver is rejected at startup.
- Production rejects debug mode, wildcard CORS and wildcard allowed hosts.
- List values accept comma-separated strings or JSON arrays (`NoDecode` plus a
  validator, because pydantic-settings would otherwise require JSON).

## Logging

`app/core/logging.py` installs one stdout handler. `LOG_FORMAT=json` produces
one JSON object per line with timestamp, level, logger, message, service,
environment and, when present, `request_id`, method, path, status and duration.
Uvicorn access logging is disabled so the request middleware is the single
source of access records.

## Database

- SQLAlchemy 2 async engine on `mysql+aiomysql`.
- `pool_pre_ping`, configurable pool sizing and recycle time.
- Deterministic constraint naming keeps Alembic diffs stable.
- Timestamps are server defaults (`created_at`, `updated_at`).
- IDs are UUID strings (`CHAR(36)`) for portability across MySQL versions.

### Core data model (Layer 02)

The schema is normalized into 25 core entities plus two association tables.
Every business table carries `organization_id`, and every repository query is
tenant-scoped.

| Group | Tables |
| --- | --- |
| Tenancy and access | `organizations`, `users`, `roles`, `permissions`, `role_permissions`, `user_roles` |
| People | `departments`, `employees` |
| Integration | `connectors`, `connected_accounts`, `source_events`, `connector_runs`, `connector_deliveries`, `connector_quarantines` |
| Work and AI | `work_items`, `tasks`, `ai_executions`, `approvals` |
| Collaboration | `conversations`, `messages`, `documents`, `knowledge_records` |
| Industrial | `production_lines`, `machines`, `industrial_tags`, `sensor_readings`, `anomalies`, `recommendations` |
| Operations | `audit_events`, `notifications` |

Key relationships:

```
organizations
  ├── users ──< user_roles >── roles ──< role_permissions >── permissions
  ├── departments ──< employees
  ├── connectors ──< connected_accounts ──< source_events
  ├── work_items ──1 tasks ──< ai_executions
  │       │              └──< approvals
  │       └── source_events
  ├── conversations ──< messages
  ├── documents ──< knowledge_records
  ├── production_lines ──< machines ──< industrial_tags ──< sensor_readings
  │                                          └──< anomalies ──< recommendations
  ├── audit_events
  └── notifications
```

- Work items carry the complete intake envelope required by the product:
  organization, source, source record id, title, description, sender, assignee,
  priority, category, status, due date, related task, original source reference
  and JSON metadata.
- `(organization_id, source, source_record_id)` is unique on work items, so
  ingestion is idempotent per tenant. Source events use a comparable unique key
  including `event_type`.
- AI executions are deliberately separate from tasks. A task records the
  business state; each execution records provider, model, attempt, token usage,
  cost, errors, trace id and timings.
- Approvals capture the requester, proposed action, target, change summary and
  payload; the decision adds approver, timestamp and note; execution and
  verification results are stored after the action runs.
- Soft deletion (`deleted_at`) is used for employees, connectors, work items,
  tasks, conversations, documents and knowledge records. Repositories filter
  deleted rows automatically.
- JSON is reserved for variable payloads: connector config, source-event
  payloads, metadata, approval payload/results, proposed actions, tags and
  audit before/after snapshots. Relational fields are not hidden in JSON.
- Timestamps are database-generated. The MySQL session is pinned to `+00:00`,
  so stored `DATETIME` values are UTC.

### Task lifecycle

Tasks own a 14-state lifecycle, enforced in `TaskService`:

```
new → classified → assigned → ai_working → ai_partially_completed
                                      └──→ ai_completed
ai_completed → awaiting_approval → approved → executing → completed
                              └──→ rejected
employee_required → assigned / executing / completed
any active state → failed / cancelled
```

Invalid transitions raise `409 Conflict` with the current and requested states.
`started_at` and `completed_at` are maintained by the service. AI execution
status (`queued`, `running`, `succeeded`, `failed`, `cancelled`) is tracked on
the execution row, not on the task.

### Approval flow

```
request (requester) → pending → approved → execution result → verification result
                            └──→ rejected
```

Only an approved action may record execution and verification results. The
approval keeps the original proposal payload, so a later reviewer can see what
was authorized even if the task changes.

## Tenant isolation

`organizations` is the tenant boundary.

- Repositories require an explicit `organization_id` on every call.
  `BaseRepository._tenant_clause` raises when it is empty.
- `OrganizationRepository` scopes by `id`; other repositories scope by
  `organization_id`.
- `Principal` in `app/security/context.py` is constructed only from verified
  credentials. `ensure_organization_access()` rejects cross-tenant access.
- Data routes use `get_principal` in `app/api/deps.py`: it verifies the bearer
  JWT, loads the server-side session, checks the revocation list, requires an
  active membership, resolves permissions from the database and builds
  `Principal(user_id, organization_id, roles, permissions, session_id)`.
- No code reads `X-Organization-Id`, `X-Tenant-Id` or similar headers. They are
  listed in `UNTRUSTED_TENANT_HEADERS` as an explicit anti-pattern.
- Services validate every referenced id (employee, task, machine, connector,
  user, document, …) against the same organization before writing a foreign
  key. A guessed cross-tenant id returns `404`, not a row in another tenant.

## AI layer

`app/llm` defines:

- `ChatMessage`, `LLMRequest`, `LLMResponse`, `TokenUsage`.
- `LLMProvider` with `complete()` and `health()`.
- A registry mapping `openai`, `anthropic` and `groq` to provider classes.
- Provider implementations validate key presence and fail closed until a vendor
  client is wired.

Routes and services must depend on `LLMProvider`, never on a vendor SDK. Model
names and keys live in settings, so switching providers is configuration only.

The `ml` module follows the same pattern: `Predictor` and `ModelMetadata`
contracts; pandas/NumPy/scikit-learn are imported inside implementations so the
API process starts on hosts without the scientific stack.

### Layer 06 ML intelligence

The ML engine is a separate module with an organization-scoped data adapter.
It never trusts a tenant identifier from a request. Data flows:

```text
sensor_readings
  -> IndustrialDataAdapter (tenant scope, bounded window, numeric rows)
  -> profile + suitability gate
  -> anomaly | forecast | production trend | classifier gate
  -> finding (evidence, confidence, limitations, synthetic flag)
  -> audit + inference log + optional suppression counter
```

Training is queued in `ml_training_jobs` and executed by the `ml-training` cron
task. Registry versions are `trained -> shadow -> active -> retired`, with one
active version per organization/name/scope. Isolation Forest artifacts are
joblib files under `ML_ARTIFACT_PATH`, stored as relative paths plus SHA-256
checksums; loading verifies the checksum. Statistical baselines store parameters
and metrics without an artifact. Supervised classifiers return `not_trained`
until the labelled-data gate passes. The frontend route `/ml` consumes the
typed client and labels synthetic data explicitly.

## Background work

`app/tasks` provides a registry and CLI:

```bash
python -m app.tasks.cli list
python -m app.tasks.cli run db-check
```

Jobs receive a `TaskContext` with settings, a database handle and a logger. The
CLI configures the same logging and settings as the API, so cron output is
structured and consistent. The registry is the seam where future jobs
(connector sync, embedding refresh, report generation) are added.

## Frontend

- React Router defines `/` and `/modules`; unknown routes render a 404 page.
- TanStack Query owns server state. The system health query polls every 30s;
  metadata is cached for five minutes.
- `src/lib/api/client.ts` is a small typed fetch wrapper: timeout, request id
  propagation, typed `ApiError`, and support for returning `503` bodies (used by
  the readiness endpoint).
- shadcn/ui primitives live in `src/components/ui`; design tokens are defined in
  `src/index.css` with Tailwind v4 `@theme inline`.
- `VITE_API_BASE_URL` defaults to `/api/v1`; the dev server proxies `/api` to
  the backend.

The production build is static and can be served by Apache, nginx or cPanel
without Node.js.

## Key decisions

| Decision | Rationale |
| --- | --- |
| Modular monolith | Fast delivery, one deployment, clear seams for future extraction |
| Async SQLAlchemy + aiomysql | Non-blocking I/O, single MySQL driver in the app |
| MySQL only | Matches the deployment target; avoids dialect drift |
| UUID string keys | Portable across MySQL versions and safe in URLs |
| Explicit tenant parameters | Isolation is enforced by signatures, not convention |
| Provider registry for LLM | Vendor independence and testability |
| Stdlib JSON logging | No extra dependency on constrained hosting |
| a2wsgi for cPanel | Passenger is WSGI-only; the ASGI app is wrapped at the edge |

## Extension guide

1. **New endpoint**: add a schema, service method and router; include it in
   `app/api/v1/router.py`. Add tests at the API and service layers.
2. **New model**: add the model, export it in `app/models/__init__.py`, run
   `alembic revision --autogenerate`, review the diff, then upgrade.
3. **New module**: create a package with contracts and a docstring. Depend
   inward, do not import `api`.
4. **New LLM provider**: implement `LLMProvider`, register it in
   `app/llm/registry.py`, add settings and tests.
5. **New connector**: subclass `ConnectorDefinition`, register it in
   `app/connectors/bootstrap.py`, and read tenant values from `ConnectorContext`.
   Do not bypass `ConnectorIngestionService` for delivery idempotency,
   quarantine or retries.

## Connector ingestion flow

```
CSV upload / signed webhook / future poll
  → connector receive() or fetch()
  → RawRecord[]
  → normalize() → NormalizedRecord
  → validate()
  → delivery identity (tenant + connector + source + event + record id)
  → source event (unique per tenant)
  → optional work item
  → run counters, connector health, audit event
```

Failures split into data errors (quarantine immediately) and transient errors
(exponential backoff, then quarantine). The `connector-retry` cron task
replays due deliveries. The public webhook path authenticates the raw body with
an HMAC secret; no bearer token or tenant header is accepted there.

## Authentication and tenant security (Layer 05A)

```text
credentials → rate limiter → Argon2 verify → session + access/refresh tokens
                              ↓
                     optional TOTP challenge (single-use)
                              ↓
request → get_principal → session, user, organization, membership, MFA policy
                              ↓
                    central route → permission map
                              ↓
                    service → tenant-scoped repository
```

- Credentials are checked against database-backed buckets by IP and account.
  Failed logins increment a capped lockout. Buckets survive restarts and are
  shared by Passenger workers.
- MFA is TOTP with encrypted secrets, hashed one-time recovery codes and a
  short-lived challenge token consumed through `revoked_access_tokens`.
- WebAuthn passkeys use server-side one-time challenges (`webauthn_challenges`)
  and store only public keys and signature counters. Passkeys can satisfy the
  MFA policy and support passwordless sign-in.
- Organization `mfa_required` is enforced in `get_principal`, not only in the
  UI. Non-enrolled principals can reach only profile, current organization and
  MFA endpoints.
- Sensitive actions require a session-bound step-up token with a short TTL.
  Platform tenant lifecycle actions and tenant SMTP changes use this gate.
- Platform tenant lifecycle actions require `users.is_superuser` and write both
  an audit event and an organization lifecycle event.
- Email delivery is transactional: the outbox row is written with the business
  change, then the `email-outbox` cron task delivers it with exponential
  backoff. A provider outage cannot lose a reset, verification or invitation
  token. A tenant can override the platform relay with an encrypted SMTP
  password and sender/branding identity.
- Forwarded headers are trusted only when the immediate peer is an allow-listed
  proxy, so clients cannot forge their IP to evade rate limits.

## Constraints

- Authentication is implemented as a session-backed bearer-token slice.
  Refresh tokens rotate and are stored hashed; refresh and logout require CSRF
  double-submit. Identities are global by email; organization access is
  expressed through memberships.
- Role administration is guarded: only an owner or platform administrator can
  grant `owner`/`superadmin`, and a new role cannot contain permissions the
  actor does not hold.
- No background worker process; cron is the execution model.
- Rate limiting is database-backed rather than an in-memory or Redis cache. It
  is correct across workers but adds one small write path to credential
  endpoints. A shared cache can replace it without changing callers.
- Email delivery is a cron-driven outbox, not a broker-backed worker.
- Readiness covers MySQL only; additional dependencies must be added to
  `SystemService.readiness`.


## Layer 10 AI Companion boundary

- `app/companion` is a consumer of existing work, industrial, Copilot and
  workforce services. It does not own a second task or approval model.
- `CompanionContextAssembler` is deterministic and permission-aware. It runs
  before the optional LLM call and records section statuses for missing sources.
- Companion conversations are collaboration conversations with
  `metadata_json.surface = "companion"` and remain private to their creator
  inside the organization.
- Handoffs create existing tasks, approvals, Copilot investigations or
  workforce runs. Approval handoffs keep the separation-of-duties rule.
- The LLM only synthesizes narrative and citations. It cannot grant access,
  execute an action or invent a source.

## Layer 13 production intelligence boundary

- `app/production/contracts.py` owns production vocabularies;
  `app/services/production.py` owns aggregation, monitoring, trends, data health,
  targets, downtime, alert evaluation and reports.
- The service reads existing `sensor_readings`, `ml_findings`, production lines,
  machines and tags. It does not duplicate telemetry or ML storage.
- Output uses a production-count tag and an explicit baseline. Missing, stale
  and bad-quality readings produce `no_data`, `stale` or `bad_quality`.
  Utilization is `unavailable` without reliable downtime events; OEE is never
  fabricated.
- Alerts are advisory records. Acknowledging, assigning, resolving and creating
  maintenance tasks do not approve or execute production changes.
- Copilot investigations are linked by tenant-scoped ID or created through the
  existing Copilot service. Production reports preserve evidence status and
  limitations.

## Layer 12 organizational memory boundary

- `app/memory` owns controlled vocabularies and the deterministic local
  embedder. `app/services/memory.py` owns ingest, deduplication, chunking,
  search, feedback, versions, learning events and retention metadata.
- Memory is a consumer of existing documents, tasks, investigations, workflow
  runs, knowledge records and connected records. It does not duplicate those
  stores; ingest creates a durable retrieval record with provenance.
- Every retrieval applies the tenant clause and the caller's access scope in
  the service. Private records are owner-only; department records require the
  caller's employee department.
- Copilot, Companion and AI Workforce retrieve memory through the service. The
  LLM never receives memory the caller cannot read.
- Feedback is append-only and corrections create a new immutable version.
  Verification status is explicit; stale or incorrect memory is not silently
  reused.

## Layer 11 multi-provider LLM gateway boundary

- `app/llm` owns the vendor-neutral request/response contracts and the
  OpenAI, Anthropic, Groq and Gemini adapters. `app/services/llm_gateway.py`
  owns tenant configuration, routing, fallback, usage and circuit state.
- Copilot, AI Workforce and AI Companion call `LLMGateway.complete` or
  `LLMGateway.stream`; no feature module calls a vendor SDK or HTTP endpoint.
- Routing policies are keyed by operation type and organization. A request
  uses only the default provider unless an enabled policy explicitly opts into
  fallback. Industrial investigations default to sensitive and cannot fall
  back automatically.
- Provider adapters normalize authentication, rate-limit, timeout, network,
  model, invalid-request, invalid-response and structured-output failures.
  Retries apply only to transient categories.
- Every attempt is recorded in `llm_usage_events` with provider, model,
  operation, user, latency, attempt count, token usage, cost, error category
  and fallback attribution. Prompts and credentials are never stored there.
- Prometheus counters and a duration histogram are emitted at the gateway, so
  all callers share the same observability path.
