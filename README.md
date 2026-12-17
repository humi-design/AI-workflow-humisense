# Humisense Brain

Industrial AI Operating System — foundation release.

Humisense Brain is a modular monolith for industrial intelligence: a typed React
console, a hardened FastAPI service, MySQL 8 persistence with migrations, a
provider-independent LLM gateway, and a deployment shape that fits a
cPanel-style host.

This release establishes the platform layer, the Layer 02 core data
foundation (25 tenant-scoped entities for industrial operations, work intake,
AI activity, approvals, connected systems, telemetry and knowledge), the React
operating shell, the Layer 04 connector platform, and production-shaped
authentication. Registration, login, rotating refresh sessions, revocation,
logout, organization membership, invitations and organization switching are
implemented end to end. CSV upload, signed webhooks, Canary Labs historian
polling, configurable REST JSON polling, email, Microsoft Teams, Slack, WhatsApp
Business, ERP, CRM, custom manufacturing, OPC-UA and MQTT adapters are
implemented. The provider-independent LLM gateway, tenant-scoped agent runtime,
workflow orchestration with approval gates, statistical ML pipeline, the Layer 06 ML
intelligence engine (data-quality assessment, anomaly detection, forecasting,
drift, findings and a checksum-verified model registry), the Layer 07 Industrial
Copilot (grounded investigations, evidence citations, knowledge retrieval and
approval-gated actions), retention policies, alert rules and Prometheus metrics
are operational. Layer 15 adds request-body limits, SSRF-safe outbound
transports, tool-argument schema validation, log redaction, broader audit
coverage and production configuration checks; see
[docs/LAYER_15_SECURITY_AUDIT.md](docs/LAYER_15_SECURITY_AUDIT.md). A labelled
demo dataset can be seeded locally. No credentials are seeded and no tenant
identity is accepted from a request header.
Layer 16 packages the cPanel production deployment: compatibility audit,
Passenger lifespan adapter, cron overlap guards, backup/restore, rollback and
end-to-end smoke tests. Actual cPanel deployment is still blocked pending host
access; see [`docs/LAYER_16_CPANEL_DEPLOYMENT.md`](docs/LAYER_16_CPANEL_DEPLOYMENT.md).

## Stack

| Layer | Technology |
| --- | --- |
| Frontend | React 19, Vite 7, TypeScript 5.9, Tailwind CSS 4, shadcn/ui, React Router 7, TanStack Query 5 |
| Backend | Python 3.11+, FastAPI, Pydantic 2, SQLAlchemy 2 (async), Alembic |
| Database | MySQL 8 (utf8mb4) |
| AI | Provider-independent contracts for OpenAI, Anthropic Claude, Groq and Google Gemini |
| ML | Python, pandas, NumPy, scikit-learn (data-quality assessment, robust z-score/EWMA/Isolation Forest, chronological forecasting, drift and a versioned model registry) |
| Deployment | Static frontend build, Python WSGI/ASGI app, cron-compatible tasks |

## Repository layout

```
.
├── backend/                 FastAPI modular monolith
│   ├── app/
│   │   ├── api/             v1 routers and dependencies
│   │   ├── core/            settings, logging, errors, middleware
│   │   ├── database/        async engine, sessions, declarative base
│   │   ├── models/          25 core entities, enums and mixins
│   │   ├── schemas/         Pydantic contracts
│   │   ├── repositories/    organization-scoped data access
│   │   ├── services/        business services
│   │   ├── security/        password, JWT, MFA, tenant and authorization primitives
│   │   ├── connectors/      connector contracts, registry, CSV and webhook adapters
│   │   ├── intelligence/    insight engine contracts
│   │   ├── llm/             provider-independent LLM gateway
│   │   ├── ml/              assessment, features, anomaly, forecasting, drift, findings, registry, training and inference
│   │   ├── agents/          bounded tool contracts
│   │   ├── workflows/       workflow contracts
│   │   ├── memory/          namespaced memory contracts
│   │   └── tasks/           cron task registry and CLI
│   ├── alembic/             migration environment and versions
│   ├── tests/               pytest suite (real MySQL)
│   ├── alembic.ini
│   ├── passenger_wsgi.py    cPanel Passenger entrypoint
│   ├── pyproject.toml
│   └── requirements*.txt
├── frontend/                React web console
│   ├── src/components/ui/   shadcn/ui primitives
│   ├── src/lib/api/         typed API client and contracts
│   ├── src/pages/           routed pages
│   └── vite.config.ts       dev server + /api proxy + Vitest config
├── docs/                    architecture, deployment, security
├── scripts/mysql-init/      local test database bootstrap
├── docker-compose.yml       local MySQL 8 only
└── Makefile                 common commands
```

## Prerequisites

- Python 3.11 or newer
- Node.js 20.19+ (Node 22 LTS or 24 recommended) and npm 10+
- MySQL 8.0+ (8.4 is used locally)
- Docker Compose (optional, recommended for local MySQL)

## Quick start

All commands run from the repository root unless stated otherwise.

### 1. Start MySQL 8

```bash
docker compose up -d mysql
docker compose ps
```

The container creates two schemas and a development user:

- `humisense` (application)
- `humisense_test` (automated tests)
- user `humisense` with password `humisense_dev_pw`

To use an existing MySQL server instead, see
[Manual database setup](#manual-database-setup).

### 2. Start the backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-dev.txt

cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
# Paste the generated value into SECRET_KEY in backend/.env.

# Apply migrations, then run the API.
alembic upgrade head
# Existing databases only: add new permissions to existing default roles.
python -m app.tasks.cli sync-permissions
uvicorn app.main:app --reload --port 8000
```

The API listens on `http://127.0.0.1:8000`.

### 3. Start the frontend

In a second terminal:

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` to
`http://127.0.0.1:8000`, so no CORS configuration is needed for local
development.

### 4. Verify

```bash
curl -i http://127.0.0.1:8000/api/v1/health/live
curl -i http://127.0.0.1:8000/api/v1/health/ready
curl http://127.0.0.1:8000/api/v1/meta

# Through the Vite proxy (proves frontend/backend communication):
curl http://127.0.0.1:5173/api/v1/health
```

Interactive API documentation is available at `http://127.0.0.1:8000/docs`
when `ENABLE_DOCS=true`.

### 5. Create the first organization

Registration is the only public write path. It creates the organization, the
owner user, an active membership, the default roles and an authenticated
session.

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/auth/register \
  -H 'Content-Type: application/json' \
  -d '{
    "organization_name": "North River Works",
    "organization_slug": "north-river",
    "email": "owner@northriver.example",
    "password": "replace-with-a-long-password",
    "full_name": "Maya Chen"
  }'
```

The response contains a short-lived access token and the current session
bundle. Login failures are deliberately generic so they do not disclose
whether an email exists. The refresh token is set as an HttpOnly cookie scoped to
`/api/v1/auth`; the CSRF token is returned in the body and set as a
non-HttpOnly cookie. Send `Authorization: Bearer <access_token>` on API calls
and `X-CSRF-Token: <csrf_token>` on refresh and logout calls.

Open `http://localhost:5173` and sign in with the same credentials. The
frontend keeps the access token in memory only and restores the session with
the HttpOnly refresh cookie.

### 6. Optional: seed the labelled demo workspace

The seed is idempotent and refuses to run when `ENVIRONMENT=production`.

```bash
cd backend
python -m app.tasks.cli seed-demo
# Rebuild the demo workspace from scratch:
python -m app.tasks.cli seed-demo --reset
```

Demo login: `owner@humisense.demo` / `DemoPass!2345`. Every demo record is
labelled `SIMULATED` or `DEMO` in its title or metadata. The seed creates an
organization, owner, employees, departments, tasks, approvals, work items,
documents, knowledge records, audit history and three connectors (CSV, Canary
and webhook). It never uses real customer data.

## Frontend console

The console is a Vite + React + TypeScript SPA with a persistent operating
shell:

| Route | Surface |
| --- | --- |
| `/` | Morning briefing, today's work, approvals, line health and agent activity |
| `/inbox` | Unified work queue with search, source/status/priority filters and manual capture |
| `/production` | Asset hierarchy, line health, anomalies and shift output |
| `/copilot` | Grounded industrial copilot conversation with visible context and guardrails |
| `/ml` | Data-quality assessment, anomaly scans, forecasts, production trend, findings and model registry |
| `/workforce` | Agent roster, capacity and governance boundaries |
| `/companion` | Full-page companion conversation |
| `/documents` | Document upload, version history, knowledge records and tenant-scoped search |
| `/operations` | Task board, comments, employees, departments and the audit trail |
| `/connectors` | Connector catalog, onboarding wizard, health, sync history and quarantine |
| `/settings` | Organization, access, connections, notifications, appearance and platform health |
| `/login` | Sign in to an existing account |
| `/register` | Create an organization and its first owner |

All workspace routes are protected. The shell restores a session from the
HttpOnly refresh cookie on page load, refreshes the access token before it
expires, and redirects unauthenticated visitors to `/login`. Domain surfaces read tenant-scoped API data. Authenticated screens show empty
states when the API has no records; they never substitute simulated production
records. The companion and copilot send prompts through the authenticated,
provider-neutral completion endpoint. Health, metrics and service metadata are
always read from the API. The shell never trusts an organization id from a
request header.

## Manual database setup

If you are not using Docker, run these statements as a MySQL administrator.
Replace the password and, on cPanel, the account prefix (`cpaneluser_`).

```sql
CREATE DATABASE humisense
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE humisense_test
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

CREATE USER 'humisense'@'localhost' IDENTIFIED BY 'replace-with-a-strong-password';
GRANT ALL PRIVILEGES ON humisense.* TO 'humisense'@'localhost';
GRANT ALL PRIVILEGES ON humisense_test.* TO 'humisense'@'localhost';
FLUSH PRIVILEGES;
```

Use the application URL format below. URL-encode special characters in the
password.

```dotenv
DATABASE_URL=mysql+aiomysql://humisense:replace-with-a-strong-password@127.0.0.1:3306/humisense?charset=utf8mb4
```

For the test suite, override `TEST_DATABASE_URL` if your test schema differs
from the default:

```bash
TEST_DATABASE_URL='mysql+aiomysql://humisense:secret@127.0.0.1:3306/humisense_test?charset=utf8mb4' \
  .venv/bin/python -m pytest
```

## Migrations

```bash
cd backend
source .venv/bin/activate

alembic upgrade head                              # apply all migrations
alembic current                                   # show the applied revision
alembic revision --autogenerate -m "describe change"  # create a new revision
alembic downgrade -1                              # roll back one revision
```

The latest revision (`e2b3c4d5e6f7`) adds the Layer 06 ML intelligence tables:
model evaluations, reference distributions, training jobs, inference logs,
data-quality reports, findings, feedback, suppressed findings and method
recommendations, plus scoped registry columns on `ml_models`. The previous
revision (`d1a2b3c4d5e6`) added Layer 05 Canary historian integration.
The revision before that (`b2c3d4e5f6a7`) added approval expiry timestamps and task
comment indexes for Layer 05F. The revision `a1b2c3d4e5f6` added
Layer 05B: tenant SMTP and branding, WebAuthn passkey credentials and one-time
challenges, plus step-up re-authentication. Layer 05A (`2645bbcf9557`) added user lock state, MFA
credentials and recovery codes, rate-limit buckets, revoked MFA challenges,
durable email outbox, organization lifecycle status/history and security events.
The initial migration creates `organizations` and `users`. The authentication
migration makes email globally unique so one person has one identity, while
memberships let that identity join several organizations. The Layer 02
migration (`1fb9c7ca781d`) adds the core data architecture: roles, permissions,
departments, employees, connectors, connected accounts, source events, work
items, tasks, AI executions, approvals, conversations, messages, documents,
production lines, machines, industrial tags, sensor readings, anomalies,
recommendations, audit events, notifications and knowledge records.

## Tests and quality gates

```bash
# Backend: 183 tests against real MySQL 8 (schema is migrated automatically).
cd backend && .venv/bin/python -m pytest

# Backend lint.
cd backend && .venv/bin/ruff check .

# Frontend: 42 tests (Vitest + Testing Library, real HTTP server for the client).
cd frontend && npm test

# Frontend lint, typecheck and production build.
cd frontend && npm run lint && npm run typecheck && npm run build

# Browser E2E: 4 Playwright tests (starts backend and Vite automatically).
# One-time browser install: npx playwright install chromium
cd frontend && npx playwright test

# Frontend typecheck and production build.
cd frontend && npm run build
```

Quality gate checklist for this layer:

| Gate | Command | Expected |
| --- | --- | --- |
| Frontend builds | `cd frontend && npm run build` | `dist/` generated |
| Backend starts | `uvicorn app.main:app --port 8000` | startup log with `database_connected` |
| MySQL connectivity | `curl -i localhost:8000/api/v1/health/ready` | `200`, `database.status=ok` |
| Alembic migrations | `cd backend && alembic upgrade head` | reaches head |
| Health endpoint | `curl localhost:8000/api/v1/health/live` | `200` |
| Tests pass | `pytest`, `npm test`, `npx playwright test` | 183 + 42 + 4 passing |
| README setup | follow this document | reproducible |

## API surface

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Service identity and links |
| `GET` | `/api/v1/health` | Aggregate health with dependency checks |
| `GET` | `/api/v1/health/live` | Liveness probe (process only) |
| `GET` | `/api/v1/health/ready` | Readiness probe (returns `503` when degraded) |
| `GET` | `/api/v1/meta` | Version, environment and module registry |
| `POST` | `/api/v1/auth/register` | Create an organization and owner session |
| `POST` | `/api/v1/auth/login` | Authenticate and create a session |
| `POST` | `/api/v1/auth/refresh` | Rotate a refresh token and issue a new access token |
| `GET` | `/api/v1/auth/me` | Current user, organization, roles and permissions |
| `POST` | `/api/v1/auth/logout` | Revoke the current session |
| `POST` | `/api/v1/auth/logout-all` | Revoke every session for the user |
| `GET` | `/api/v1/auth/mfa/status` | Read MFA enrollment and enabled state |
| `POST` | `/api/v1/auth/mfa/enroll` | Start TOTP enrollment (password re-authentication) |
| `POST` | `/api/v1/auth/mfa/activate` | Confirm TOTP and return one-time recovery codes |
| `POST` | `/api/v1/auth/mfa/verify` | Complete a login challenge (TOTP or recovery code) |
| `POST` | `/api/v1/auth/mfa/disable` / `recovery-codes/regenerate` | Re-authenticated MFA changes |
| `GET` | `/api/v1/auth/sessions` | List the caller's active sessions |
| `DELETE` | `/api/v1/auth/sessions/{id}` | Revoke one of the caller's sessions |
| `POST` | `/api/v1/auth/step-up` | Re-authenticate for a sensitive action |
| `GET` | `/api/v1/auth/passkeys` | List the caller's passkeys |
| `POST` | `/api/v1/auth/passkeys/register/options` / `verify` | Register a WebAuthn passkey |
| `POST` | `/api/v1/auth/passkeys/login/options` / `verify` | Passwordless passkey sign-in |
| `DELETE` | `/api/v1/auth/passkeys/{id}` | Remove a passkey after password re-authentication |
| `POST` | `/api/v1/auth/switch-organization` | Issue a session for another active membership |
| `POST` | `/api/v1/auth/invitations/accept` | Accept an invitation and create/attach a user |
| `POST` | `/api/v1/auth/password-reset/request` / `confirm` | Password reset flow |
| `POST` | `/api/v1/auth/email-verification/request` / `confirm` | Email verification flow |
| `GET/PATCH` | `/api/v1/organizations/current` | Read or update the current organization |
| `PUT` | `/api/v1/organizations/current/email` | Tenant SMTP, sender and branding settings (step-up) |
| `GET` | `/api/v1/organizations/current/email/outbox` / `stats` | Delivery dashboard |
| `POST` | `/api/v1/organizations/current/email/outbox/{id}/retry` | Retry a failed email |
| `GET/PATCH` | `/api/v1/organizations/current/members` | List or change memberships |
| `POST/DELETE` | `/api/v1/organizations/current/members/{id}/roles` | Assign or remove membership roles |
| `GET/POST` | `/api/v1/organizations/current/invitations` | List or create invitations |
| `POST` | `/api/v1/organizations/current/invitations/{id}/resend` / `revoke` | Reissue a one-time token or revoke an invitation |
| `POST` | `/api/v1/organizations/current/members/{id}/unlock` | Clear a sign-in lock |
| `POST` | `/api/v1/organizations/current/members/{id}/mfa-reset` | Reset a member's MFA |
| `GET/POST` | `/api/v1/platform/organizations` | Platform-admin tenant inventory and lifecycle |
| `POST` | `/api/v1/platform/organizations/{id}/suspend` / `reactivate` / `archive` | Tenant lifecycle with audit history |
| `GET/POST` | `/api/v1/work-items` | Work intake list/create |
| `GET/PATCH/DELETE` | `/api/v1/work-items/{id}` | Read, update, soft delete |
| `GET/POST` | `/api/v1/tasks` | Business task list/create |
| `PATCH` | `/api/v1/tasks/{id}/status` | Enforce the AI task lifecycle |
| `GET/POST` | `/api/v1/tasks/{id}/ai-executions` | Start/list AI execution attempts |
| `PATCH` | `/api/v1/ai-executions/{id}/complete` | Record execution result and usage |
| `GET` | `/api/v1/approvals` | List approvals |
| `POST` | `/api/v1/tasks/{id}/approvals` | Request approval |
| `POST` | `/api/v1/approvals/{id}/decision` | Approve or reject |
| `POST` | `/api/v1/approvals/{id}/result` | Record execution/verification result |
| `GET/POST` | `/api/v1/departments`, `/api/v1/employees` | People directory |
| `GET/POST` | `/api/v1/connectors` | Connector lifecycle and configuration |
| `GET` | `/api/v1/connectors/catalog` | Supported connector definitions and readiness |
| `POST` | `/api/v1/connectors/{id}/connect`, `/disconnect`, `/test` | Authenticate, disconnect or test |
| `POST` | `/api/v1/connectors/{id}/csv` | Upload CSV rows into the ingestion pipeline |
| `POST` | `/api/v1/connectors/{id}/sync` | Poll an operational connector |
| `POST` | `/api/v1/webhooks/{webhook_key}` | Public HMAC-signed webhook receiver |
| `GET` | `/api/v1/connectors/{id}/health` | Connector health and quarantine count |
| `GET` | `/api/v1/connectors/{id}/runs`, `/deliveries`, `/quarantine` | Delivery history |
| `POST` | `/api/v1/connectors/{id}/quarantine/{qid}/retry`, `/discard` | Replay or dismiss a bad record |
| `GET/POST` | `/api/v1/connected-accounts` | Connected system accounts |
| `GET/POST` | `/api/v1/source-events` | Idempotent inbound events |
| `POST` | `/api/v1/source-events/{id}/work-item` | Convert an event to work |
| `GET/POST` | `/api/v1/conversations`, `/api/v1/documents` | Collaboration records |
| `GET/POST` | `/api/v1/knowledge-records` | Organizational knowledge |
| `GET/POST` | `/api/v1/production-lines`, `/api/v1/machines` | Plant assets |
| `GET/POST` | `/api/v1/industrial-tags`, `/api/v1/sensor-readings` | Tags and readings |
| `GET` | `/api/v1/industrial-tags/{id}/readings` | Reading history |
| `GET/POST/PATCH` | `/api/v1/anomalies`, `/api/v1/recommendations` | Insights and actions |
| `POST` | `/api/v1/ml/assessment`, `/api/v1/ml/method-recommendations` | Data-quality profile and defensible method recommendation |
| `GET` | `/api/v1/ml/data-quality/{machine_id}` | Per-sensor quality reports |
| `POST` | `/api/v1/ml/inference/anomaly`, `/forecast`, `/classify`, `/production` | Bounded inference |
| `GET` | `/api/v1/ml/findings` | Structured, evidence-backed findings |
| `POST` | `/api/v1/ml/findings/{id}/feedback`, `/acknowledge`, `/resolve` | Human review lifecycle |
| `GET` | `/api/v1/ml/models`, `/api/v1/ml/models/{name}/versions` | Registry and version history |
| `POST` | `/api/v1/ml/models/{name}/train` | Queue a bounded training job |
| `POST` | `/api/v1/ml/models/{name}/versions/{version}/promote`, `/rollback`, `/retire` | Lifecycle changes with audit |
| `GET` | `/api/v1/ml/training-jobs/{id}`, `/api/v1/ml/drift/{machine_id}` | Job status and drift monitoring |
| `GET` | `/api/v1/ml/overview`, `/api/v1/ml/health`, `/api/v1/ml/copilot/findings` | Dashboard, engine health and advisory Copilot contract |
| `GET/POST` | `/api/v1/copilot/conversations` | List or create Copilot investigations |
| `GET/PATCH` | `/api/v1/copilot/conversations/{id}` | Conversation detail with messages and investigations |
| `POST` | `/api/v1/copilot/conversations/{id}/messages` | Ask a grounded question and persist the answer |
| `GET/POST` | `/api/v1/copilot/investigations` | List or run an investigation |
| `GET` | `/api/v1/copilot/investigations/{id}` | Evidence, facts, hypotheses, limits and recommendations |
| `GET` | `/api/v1/copilot/recommendations` | Caller-scoped recommendations |
| `GET/POST` | `/api/v1/copilot/actions` | List or draft an approval-gated action |
| `PATCH` | `/api/v1/copilot/actions/{id}` | Edit a draft; edits invalidate an existing approval |
| `POST` | `/api/v1/copilot/actions/{id}/submit` | Create the linked task and approval request |
| `POST` | `/api/v1/copilot/actions/{id}/approve` | Approve or reject; self-approval is refused |
| `POST` | `/api/v1/copilot/actions/{id}/execute` | Execute an approved internal action |
| `GET/POST` | `/api/v1/copilot/knowledge` | List or upload citable knowledge sources |
| `DELETE` | `/api/v1/copilot/knowledge/{document_id}` | Soft-delete a knowledge source |
| `GET` | `/api/v1/copilot/context` | Assets, source availability and capabilities |
| `GET` | `/api/v1/audit-events` | Tenant audit trail |
| `GET/PATCH` | `/api/v1/notifications` | Caller's notifications |
| `GET/POST` | `/api/v1/roles`, `/api/v1/permissions` | Access catalogue (tenant admin; global permissions need `superadmin`) |
| `GET` | `/docs` | OpenAPI UI (when enabled) |

Every path except `/`, health, meta, docs, registration/login/refresh,
password-reset/email-verification confirmation, invitation acceptance, the
static connector catalog and the HMAC-authenticated webhook receiver requires
`Authorization: Bearer <JWT>`. Access tokens are bound to a server-side
session, checked against a revocation list and validated against the user,
organization and active membership on every request. The organization is read
from the verified token; `X-Organization-Id` and similar headers are ignored.
Authorization is permission-based through a central route-to-permission map,
not through role names embedded in the client. Platform administration requires
the database `is_superuser` flag, never a token role. When an organization sets
`mfa_required`, a principal without an enabled authenticator may only read its
profile, organization, and MFA endpoints until enrollment is complete.

Errors always use one envelope:

```json
{
  "error": {
    "code": "not_found",
    "message": "Not Found",
    "details": null,
    "request_id": "6fd239377ea74865a022925ecfc83d8c"
  }
}
```

Every response carries `X-Request-ID`; structured logs use the same value.

## Core data model (Layer 02)

The initial data foundation is intentionally normalized rather than one wide
table. Every business entity carries `organization_id` and every repository
query requires it.

| Group | Entities |
| --- | --- |
| Tenancy and access | Organization, User, Organization Membership, Invitation, Role, Permission, UserRole, Auth Session, Revoked Access Token, Password Reset Token, Email Verification Token |
| People | Department, Employee |
| Integration | Connector, Connected Account, Source Event |
| Work and AI | Work Item, Task, AI Execution, Approval |
| Collaboration | Conversation, Message, Document, Knowledge Record |
| Industrial | Production Line, Machine, Industrial Tag, Sensor Reading, Anomaly, Recommendation |
| Operations | Audit Event, Notification |

Key rules:

- **Work items** carry source, source record id, title, description, sender,
  assignee, priority, category, due date, status, related task, original source
  reference and JSON metadata. `(organization_id, source, source_record_id)` is
  unique so ingestion is idempotent per tenant.
- **Tasks** own the 14-state AI lifecycle: `new`, `classified`, `assigned`,
  `ai_working`, `ai_partially_completed`, `ai_completed`, `employee_required`,
  `awaiting_approval`, `approved`, `executing`, `completed`, `rejected`,
  `failed`, `cancelled`. Invalid transitions return `409`.
- **AI executions** are separate rows from the business task. Provider, model,
  attempt, tokens, cost, errors, trace id and timestamps are recorded without
  overwriting task history.
- **Approvals** record requester, proposed action, target, change summary and
  payload, then decider, decision timestamp, execution result and verification
  result.
- **Soft deletion** applies to employees, connectors, work items, tasks,
  conversations, documents and knowledge records. Repositories filter
  `deleted_at IS NULL`; history remains available for audit.
- **JSON columns** are limited to genuinely variable payloads: connector config,
  event payloads, metadata, approval payload/results, proposed actions, tags and
  audit before/after snapshots.
- **UTC timestamps** are database defaults; the MySQL session is pinned to
  `+00:00`.

All data routes are tenant-scoped from a verified JWT. Tokens are issued by
the registration and login endpoints and are bound to a server-side session.
Tests exercise the public auth API and also create sessions directly when a
test needs a specific permission set.

## Connector platform (Layer 04)

Every source implements the same stateless contract in
`backend/app/connectors/base.py`:

```text
validate_config → connect/authenticate → receive | fetch → normalize
                → validate → delivery identity → source event → work item
```

- **Registry**: `build_connector_registry()` registers one definition per
  connector type at startup. `GET /connectors/catalog` reports which adapters
  are operational and which are prepared.
- **Operational today**: `csv` (tenant-scoped file upload with configurable
  field mapping), `webhook` (unguessable URL key plus HMAC-SHA256 signature
  over the raw body, replay window and JSON validation), `email` polling, and
  `canary` (Canary Labs Views Read API 21.4).
- **Prepared interfaces**: `teams`, `slack`, `whatsapp_business`, `erp`, `crm`,
  `custom`, `rest`, `opcua`, `mqtt` and `other`. They define configuration and
  credential fields but return `501` until a real vendor adapter is built and
  tested.
- **Credentials**: connector credentials and webhook secrets are encrypted with
  Fernet before persistence and are never returned by an API response. Set
  `CONNECTOR_ENCRYPTION_KEY` in production; otherwise the key is derived from
  `SECRET_KEY`.
- **Idempotency**: each delivery has a deterministic key and a tenant-scoped
  unique constraint. Replaying the same CSV or webhook event returns
  `records_duplicate` and does not create a second source event.
- **Quarantine**: malformed rows are persisted with their payload and error,
  not dropped. Operators can retry or discard them through the API.
- **Retries**: transient failures use exponential backoff. Run
  `python -m app.tasks.cli run connector-retry` from cron to replay due
  deliveries and quarantine exhausted ones.
- **Tenant isolation**: connector lookup, runs, deliveries, quarantine and
  source events all carry `organization_id`. The public webhook endpoint is
  the only unauthenticated data path, and it authenticates the request with the
  connector's HMAC secret.

Example CSV upload:

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/connectors/$CONNECTOR_ID/csv" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -F "file=@work.csv;type=text/csv"
```

Example webhook signature:

```bash
BODY='{"id":"evt-1","title":"Line stopped"}'
SIGNATURE=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$WEBHOOK_SECRET" -hex | sed 's/^.* //')
curl -X POST "$WEBHOOK_URL" \
  -H "Content-Type: application/json" \
  -H "X-Humisense-Signature: sha256=$SIGNATURE" \
  -H "X-Humisense-Timestamp: $(date +%s)" \
  --data "$BODY"
```

## Canary historian (Layer 05)

The Canary integration is a real, read-only implementation of the Canary Views
Read API 21.4. It discovers views, assets and tags, maps tags to machines,
synchronizes historical readings, polls live-data tokens, preserves source
quality and computes freshness from source timestamps.

```bash
cd backend
source .venv/bin/activate
alembic upgrade head
python -m app.tasks.cli seed-demo
python -m app.tasks.cli seed-canary --scenario mixed --history-hours 6
```

Open `http://localhost:5173/canary`. The seed command creates a clearly labelled
SIMULATED connection for local verification. It is disabled when
`ENVIRONMENT=production`. Real connections use an access token, Windows account
or anonymous access, and are configured from the same page.

- **Read-only**: the adapter never writes to a historian, PLC or machine.
- **Quality**: `Good`, `Bad`, `Uncertain` and `No Data` are preserved. Missing
  values are counted and marked `MISSING`; they are never converted to zero.
  Unknown vendor codes stay `UNKNOWN`.
- **Idempotency**: `(organization_id, tag_id, source, source_reading_id)` is unique, so
  replays and live polls do not duplicate readings.
- **Freshness**: `LIVE`, `DELAYED`, `STALE` and `MISSING` come from the source
  timestamp, not from Humisense ingestion time.
- **Scheduling**: run `canary-sync` every five minutes and `canary-live-poll`
  every minute from cPanel cron.
- **Tenant isolation**: connections, tags, assets, mappings, sync state, live
  sessions and readings are all scoped by the authenticated organization.
- **SSRF**: private network and plain-HTTP targets are blocked unless
  `CONNECTOR_ALLOW_PRIVATE_NETWORKS` or `CONNECTOR_ALLOW_INSECURE_HTTP` is
  explicitly enabled by an administrator.

See [`docs/CANARY_INTEGRATION.md`](docs/CANARY_INTEGRATION.md) for the API
contract, endpoints, security model, cron entries and verification commands.

## ML intelligence engine (Layer 06)

Layer 06 adds a real, organization-scoped ML engine. It profiles data before
analysis, refuses unsuitable datasets, records every inference attempt, stores
model versions with SHA-256 artifact checksums, and turns statistical signals
into structured findings with evidence, confidence notes and limitations.

- **Assessment:** observation counts, missing/duplicate/invalid data, stuck
  signals, variance, sampling interval, trend and seasonality.
- **Anomaly:** robust z-score, EWMA and checksum-verified Isolation Forest.
- **Forecast:** seasonal-naive baseline, optional Holt-Winters, chronological
  holdout and baseline metrics. No random train/test split.
- **Drift:** PSI and two-sample KS monitoring against a stored reference window.
- **Classification:** gated. The API returns `not_trained` with no probability
  until the verified label pipeline meets the eligibility floor.
- **Findings:** dedupe, cooldown, per-machine noise cap, suppression counter,
  acknowledgement, resolution and human feedback. Feedback never silently
  retrains or promotes a model.
- **Registry:** `trained -> shadow -> active -> retired`, one active version per
  scope, explicit rollback, evaluation records and audit events.
- **Training:** queued through the API and executed by the `ml-training` cron
  task, not inside an HTTP request.
- **Synthetic data:** deterministic and clearly labelled `SIMULATED`; the UI
  marks it. It is never presented as real factory performance.

The engine has no LLM dependency. Copilot consumes the stable
`/api/v1/ml/copilot/findings` contract and must treat findings as advisory.
See [ML intelligence](docs/ML_INTELLIGENCE.md) for the data model, methods,
eligibility gates, API table and runbook.

## Industrial Copilot (Layer 07)

Layer 07 turns the platform into a grounded industrial reasoning surface. It is
not a generic chatbot and it is not an autonomous controller.

- **Intent and scope:** classifies machine investigations, production, quality,
  document questions, fleet scans and clarification requests. Asset, tag and time
  window are resolved inside the caller's organization. A request cannot widen
  scope through headers or prompt text.
- **Evidence:** reads ML findings, historian summaries, production, quality,
  maintenance, previous investigations, shift handovers and extracted document
  text. Every evidence record carries a stable ID, provenance, timestamp,
  quality, synthetic flag and limitations. Missing sources return an explicit
  `no_data` or `unavailable` status; the Copilot does not fabricate readings.
- **Reasoning:** Python computes facts and calculations first. The LLM may only
  synthesize narrative, hypotheses, unknowns and safe checks. It receives a
  delimited untrusted evidence block, must cite supplied evidence IDs, and its
  output is validated. Without a configured provider the deterministic fallback
  still returns a useful, evidence-backed answer.
- **Knowledge:** PDF, DOCX, TXT and CSV text is extracted and stored in the
  existing document pipeline. Excerpts are cited as untrusted reference content;
  prompt-injection text inside a document is never followed.
- **Actions:** drafts are internal records. Submission creates a task and an
  existing approval. Approval requires a different user with
  `approval.decide`; editing the draft cancels the old approval. Execution is
  limited to internal records such as a shift handover or knowledge record.
  External email or Teams delivery stays disabled until a connector is approved.
- **Permissions:** `copilot.read`, `copilot.use`, `copilot.knowledge_manage` and
  `copilot.manage` are mapped to default roles. Tenant scope always comes from
  the verified session.
- **Synthetic data:** labelled `SIMULATED` evidence is visible and marked in the
  UI. It is never presented as real factory performance.

See [Industrial Copilot](docs/LAYER_07_INDUSTRIAL_COPILOT.md) for contracts,
runbook and limitations.

## AI Workforce (Layer 09)

Layer 09 turns agents into a governed workforce. A run understands the task,
plans bounded steps, executes only authorized tools, verifies every write by
reading the authoritative record back, and requests human approval for
consequential actions.

- **Agents:** production, industrial investigation, maintenance support,
  reporting, email/communication, data analysis and a general assistant. Each
  has explicit responsibilities, tools, permission scope and execution limits.
- **Planning:** deterministic task understanding covers outcomes, constraints,
  deadlines, required and missing information. The LLM may add narrative but
  never decides authorization.
- **Tools:** a closed registry. PLC/SCADA writes, shell, raw SQL and credential
  access are permanently denied. An unauthorized agent cannot even create an
  approval for a consequential tool.
- **Approval:** the existing approval table is extended with versioning, a
  parameters hash, evidence, revision and reassignment. The requester cannot
  decide their own action. A material edit increments the version, recomputes
  the parameters hash and invalidates an approved but unexecuted decision.
  Rejection and expiry close the run without execution.
- **Evidence:** missing data is reported as unavailable, never invented.
  Documents are untrusted evidence and prompt injection inside them is ignored.
- **Frontend:** `/workforce` shows active agents, assigned work, running,
  completed, failed, awaiting approval and awaiting employee counters, execution
  history and the approval queue.

See [AI Workforce](docs/LAYER_09_AI_WORKFORCE.md) for contracts, lifecycle,
tool boundaries and tests.

## AI Companion (Layer 10)

Layer 10 adds a private, per-user productivity assistant over the existing
work, industrial, Copilot, workforce, approval and LLM interfaces.

- **Conversations:** private to their creator inside the organization. Search,
  rename and delete are available; retention hides expired threads.
- **Context:** Python assembles authorized explicit references, assigned work,
  tasks, knowledge, documents, recent conversations and decisions, industrial
  evidence and investigations. It deduplicates, caps items and characters, and
  gives every retained item a bracketed citation id.
- **Grounded answers:** the LLM may synthesize narrative and citations only.
  Unknown citation ids are filtered. A deterministic fallback works without a
  provider. Missing sources are `no_data` or `unavailable`, never invented.
- **Handoff:** a thread can become a task, report request, workforce run,
  Copilot investigation or approval request. Handoffs write an audit event and
  never execute a consequential action. Approval handoffs require a different
  employee to decide.
- **Entry points:** `/companion`, the global slide-over, Production machine
  detail, Inbox item detail, Copilot and Workforce.

See [AI Companion](docs/LAYER_10_AI_COMPANION.md) for contracts, context
boundaries and tests.

## Multi-provider LLM gateway (Layer 11)

Layer 11 centralizes every model call behind one tenant-scoped gateway.

- **Providers:** OpenAI, Anthropic Claude, Groq and Gemini adapters share chat,
  structured output, streaming where supported, token usage, model information,
  timeout and normalized error contracts.
- **Routing:** operation-type policies choose a primary provider/model and an
  optional fallback chain. Fallback is opt-in; without a policy the request uses
  only the default provider. Industrial investigations are sensitive and cannot
  fall back automatically.
- **Reliability:** bounded retries for rate limits, timeouts and provider
  outages; a per-provider circuit breaker; request cancellation; monthly token
  quotas; and key rotation without exposing credentials.
- **Observability:** every attempt records provider, model, user, operation,
  latency, attempts, tokens, cost, error category and fallback attribution.
  Prometheus counters and a duration histogram are emitted at the gateway.
- **Consumers:** Industrial Copilot, AI Workforce agents and AI Companion all
  call the same gateway. Settings exposes provider capabilities, routing
  policies and recent gateway events.

See [LLM gateway](docs/LAYER_11_LLM_GATEWAY.md) for contracts, routing rules,
error categories and tests.

## Organizational memory (Layer 12)

Layer 12 keeps what the organization has learned and makes it retrievable with
provenance.

- **Records and versions:** facts, decisions, procedures, machine history and
  prior outcomes are stored with an immutable version history.
- **Verification:** confirm, correct, outdated and incorrect feedback are
  append-only. Corrections create a new version and mark the record verified.
- **Retrieval:** keyword, semantic and hybrid search with `memory:{id}`
  citations, tenant scoping and access scopes for organization, department and
  private records.
- **Ingestion:** manual records, document upload, tasks, Copilot
  investigations, workflow runs, knowledge records and connected records.
- **Consumers:** Copilot evidence, Companion context and the AI Workforce
  `search_memory` tool.

See [Organizational memory](docs/LAYER_12_ORGANIZATIONAL_MEMORY.md) for the
data model, access rules and ingestion paths.

## Production intelligence (Layer 13)

Layer 13 turns existing industrial telemetry and ML findings into production
monitoring without inventing data.

- **Machine monitoring:** latest temperature, pressure, motor current,
  vibration and cycle-time readings with quality and source timestamps.
- **Production analytics:** output against explicit targets, line performance,
  trends by hour, shift, day or week, and data health.
- **Honest data:** missing, stale and bad-quality readings stay visible.
  Utilization and OEE are unavailable without reliable downtime records.
- **Industrial alerts:** threshold, range, change, ML-finding, stale-tag,
  quality and operational rules with deduplication and acknowledge, assign,
  resolve, maintenance-task and Copilot investigation actions.
- **Reports:** daily production, shift, machine, downtime, anomaly and
  investigation-summary reports with evidence and limitations.

See [Production intelligence](docs/LAYER_13_PRODUCTION_INTELLIGENCE.md) for the
data model, alert lifecycle and API.

## Humisense Mini (Layer 14)

Layer 14 adds a floating, compact, actionable inbox that is available from any
workspace route.

- **Mini header:** open work, resolved work, last update time, full-inbox
  expand, settings and collapse.
- **Relevant source filters:** All, Email, Teams, Slack, WhatsApp, Production
  and AI Workforce appear only when they have work or an active connector.
- **Actionable work:** open, assign to me, ask AI, open Industrial Copilot,
  review approval and mark resolved using the existing audited Inbox endpoints.
- **Actionable notifications:** pending approvals, important work, AI results,
  production alerts and failed AI tasks.
- **Compact AI companion:** ask, summarize, draft or create a real task through
  the Companion handoff, then open the full conversation.
- **Preferences:** per-user default source, configurable shortcut, badge
  visibility and collapsed/expanded state.

See [Humisense Mini](docs/LAYER_14_HUMISENSE_MINI.md) for the API, source groups
and verification.

## Configuration

Settings live in `backend/app/core/config.py` and are validated at startup.
`backend/.env` is loaded automatically; never commit it.

| Variable | Required | Notes |
| --- | --- | --- |
| `SECRET_KEY` | yes | At least 32 characters. Generate with `secrets.token_urlsafe(48)` |
| `CONNECTOR_ENCRYPTION_KEY` | production | Encrypts connector credentials and Canary tokens. Falls back to a key derived from `SECRET_KEY` in development |
| `CONNECTOR_ALLOW_PRIVATE_NETWORKS` | no | Permit private/link-local historian targets, default `false` |
| `CONNECTOR_ALLOW_INSECURE_HTTP` | no | Permit plain HTTP historian targets, default `false` |
| `COMPANION_ENABLED` | no | Enable the private AI Companion, default `true` |
| `LLM_TIMEOUT_SECONDS` | no | Default provider request timeout, default `60` |
| `LLM_MAX_OUTPUT_TOKENS` / `LLM_TEMPERATURE` | no | Gateway output and sampling defaults |
| `LLM_MAX_RETRIES` / `LLM_RETRY_BASE_DELAY_SECONDS` / `LLM_RETRY_MAX_DELAY_SECONDS` | no | Transient-failure retry budget |
| `LLM_CIRCUIT_FAILURE_THRESHOLD` / `LLM_CIRCUIT_COOLDOWN_SECONDS` | no | Per-provider circuit breaker |
| `ACCESS_TOKEN_TTL_MINUTES` | no | Access token lifetime, default `15` |
| `REFRESH_TOKEN_TTL_DAYS` | no | Refresh session lifetime, default `30` |
| `PASSWORD_RESET_TTL_MINUTES` | no | Password reset token lifetime, default `30` |
| `EMAIL_VERIFICATION_TTL_HOURS` | no | Email verification token lifetime, default `24` |
| `INVITATION_TTL_DAYS` | no | Invitation lifetime, default `7` |
| `REQUIRE_EMAIL_VERIFICATION` | no | Block sign-in until email verification, default `false` |
| `MFA_ENABLED` | no | Enable TOTP enrollment, default `true` |
| `MFA_CHALLENGE_TTL_MINUTES` / `MFA_RECOVERY_CODE_COUNT` | no | Challenge lifetime and recovery code count |
| `STEP_UP_TTL_MINUTES` | no | Step-up token lifetime, default `10` |
| `WEBAUTHN_ENABLED` / `WEBAUTHN_RP_ID` / `WEBAUTHN_RP_NAME` | passkeys | Relying-party settings; `RP_ID` is the effective domain without scheme or port |
| `WEBAUTHN_ORIGIN` | passkeys | Exact browser origin; defaults to `FRONTEND_URL` |
| `EMAIL_TRANSPORT` | no | `console` for development or `smtp` for delivery |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USERNAME` / `SMTP_PASSWORD` | SMTP | Required when `EMAIL_TRANSPORT=smtp` |
| `EMAIL_FROM_ADDRESS` / `EMAIL_FROM_NAME` | no | Sender identity |
| `EMAIL_OUTBOX_MAX_ATTEMPTS` / `EMAIL_OUTBOX_BATCH_SIZE` | no | Outbox retry and batch limits |
| `EMAIL_DEDUP_WINDOW_MINUTES` | no | Suppress duplicate security emails in the window |
| `TRUST_FORWARDED_HEADERS` / `TRUSTED_PROXY_IPS` | proxy | Only trust `X-Forwarded-*` from these peers |
| `COOKIE_SECURE` / `COOKIE_SAMESITE` | production | Must be `true` / `lax` (or `strict`) behind HTTPS |
| `COOKIE_DOMAIN` | split hosts | Shared parent domain such as `.example.com` so the API and frontend can share refresh and CSRF cookies |
| `CORS_ORIGINS` / `CORS_ALLOW_CREDENTIALS` | split hosts | Exact frontend origin and `true` when the SPA and API use different origins |
| `CONNECTOR_ENCRYPTION_KEY` | no | Optional dedicated key for connector credentials; falls back to `SECRET_KEY` |
| `DATABASE_URL` | yes | Must be `mysql+aiomysql://...` targeting MySQL 8 |
| `ENVIRONMENT` | no | `local`, `test`, `staging`, `production` |
| `DEBUG` | no | Must be `false` in production |
| `CORS_ORIGINS` | no | Comma-separated or JSON array of exact origins |
| `ALLOWED_HOSTS` | no | Comma-separated host allow-list |
| `LOG_LEVEL` / `LOG_FORMAT` | no | `LOG_FORMAT=json` in production |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | no | Connection pool sizing |
| `DB_REQUIRE_ON_STARTUP` | no | Set `true` to fail fast when MySQL is down |
| `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GROQ_API_KEY` / `GEMINI_API_KEY` | no | Provider credentials; no provider is called at boot. Gemini uses `x-goog-api-key`, never a URL query |
| `ML_ARTIFACT_PATH` | no | Model artifact directory outside the public web root, default `backend/var/ml-artifacts` |
| `ML_MAX_WINDOW_DAYS` / `ML_MAX_POINTS_PER_SERIES` | no | Hard inference/training bounds, defaults `90` and `20000` |
| `ML_MIN_ANOMALY_POINTS` / `ML_MIN_FORECAST_POINTS` | no | Suitability floors, default `30` |
| `ML_MIN_CLASSIFICATION_ROWS` | no | Classifier eligibility floor, default `200` |
| `ML_DEDUPE_WINDOW_MINUTES` / `ML_COOLDOWN_MINUTES` | no | Finding dedupe and noise cooldown, defaults `60` / `30` |
| `ML_MAX_FINDINGS_PER_MACHINE_HOUR` | no | Per-machine hourly finding cap, default `10` |
| `ML_FORECAST_HORIZON` / `ML_ISOLATION_FOREST_ESTIMATORS` | no | Defaults `24` / `100` |
| `PRODUCTION_ENABLED` | no | Enable production intelligence, default `true` |
| `PRODUCTION_STALE_AFTER_SECONDS` | no | Default tag freshness window, default `900` |
| `PRODUCTION_QUALITY_ALERT_ENABLED` | no | Raise alerts for bad-quality readings, default `true` |
| `PRODUCTION_ML_ALERT_LOOKBACK_HOURS` | no | ML finding lookback for alerts, default `24` |
| `PRODUCTION_SHIFT_HOURS` | no | Shift bucket length, default `8` |
| `PRODUCTION_MAX_TREND_POINTS` | no | Hard trend point cap, default `20000` |
| `ML_TRAINING_MAX_SECONDS` | no | Worker training budget, default `120` |
| `COPILOT_ENABLED` | no | Enable the Copilot surface, default `true` |
| `COPILOT_MAX_WINDOW_DAYS` | no | Maximum investigation window, default `90` |
| `COPILOT_MAX_EVIDENCE_ITEMS` / `COPILOT_MAX_EVIDENCE_CHARS` | no | Bounded evidence packet, defaults `40` / `12000` |
| `COPILOT_MAX_TAGS` / `COPILOT_MAX_DOCUMENTS` | no | Per-investigation source limits |
| `COPILOT_ACTION_EXPIRY_HOURS` | no | Draft action lifetime, default `168` |
| `COPILOT_LLM_MAX_TOKENS` / `COPILOT_LLM_TEMPERATURE` | no | Reasoning model budget and temperature |
| `VITE_API_BASE_URL` | build-time | Frontend base URL, default `/api/v1` |

Production safeguards are enforced by validation: debug mode, wildcard CORS
origins and wildcard allowed hosts are rejected when `ENVIRONMENT=production`.

## Module map

| Module | Responsibility |
| --- | --- |
| `api` | Versioned routes and dependency wiring |
| `core` | Settings, logging, errors, middleware |
| `database` | Async engine, session factory, declarative base |
| `models` | SQLAlchemy models and mixins |
| `schemas` | Pydantic request/response contracts |
| `repositories` | Organization-scoped queries |
| `services` | Business logic and orchestration |
| `security` | Argon2 hashing, JWT sessions, CSRF, permission map, explicit tenant context |
| `connectors` | Connector registry, credential encryption, CSV/webhook ingestion, quarantine and retries |
| `intelligence` | Domain insight engines |
| `llm` | Provider-neutral model gateway |
| `ml` | Assessment, features, anomaly, forecasting, drift, findings, model registry, training and inference |
| `copilot` | Intent, evidence retrieval, deterministic analysis, grounded reasoning, investigations, actions and knowledge citations |
| `agents` | Agent specifications and runtime |
| `workflows` | Durable orchestration |
| `memory` | Namespaced organizational memory |
| `tasks` | Cron jobs and CLI runner |

`intelligence` and `memory` remain contract layers. `ml` implements the Layer
06 engine: data-quality assessment, method eligibility, robust z-score/EWMA/
Isolation Forest anomaly detection, chronological forecasting, drift, findings,
a checksum-verified model registry and queued training. `agents`
implements a bounded tool runtime with permanent denials and approval gates.
`workflows` implements sequential execution, approval gates, resume and cancel.
`copilot` implements the Layer 07 Industrial Copilot: bounded evidence retrieval,
evidence-cited reasoning, deterministic fallback, investigations, recommendations
and approval-gated action drafts. `connectors` implements CSV, signed webhook, Canary, REST, email, Teams, Slack,
WhatsApp Business, ERP, CRM, custom manufacturing, OPC-UA and MQTT adapters.

## Security

- No secrets in source control; `.env` files are ignored.
- Registration, login, logout, refresh rotation, revocation, password reset,
  email verification and invitations are implemented. There is no fake
  authentication path.
- Access tokens are short-lived and bound to a server-side session (`sid`).
  Refresh tokens are hashed at rest, rotated on use and reused-token detection
  revokes the whole token family.
- The refresh token is an HttpOnly cookie scoped to `/api/v1/auth`. Refresh and
  logout require a matching CSRF cookie and `X-CSRF-Token` header.
- Organization scope is never read from `X-Organization-Id` or similar
  headers. It comes only from the verified token, and every request re-checks
  an active organization membership.
- Authorization uses permissions resolved from the database through a central
  route-to-permission map. Client-supplied role or tenant identifiers are not
  trusted.
- Passwords are Argon2id hashes with a minimum length of 10. Login failures,
  lockouts, MFA events, refresh reuse, membership changes and platform actions
  are audited; audit writes are committed even when the request fails.
- Login, registration, password reset, email verification, invitation
  acceptance, MFA verification and refresh endpoints are rate limited. Repeated
  login failures lock the account with capped exponential backoff.
- TOTP MFA is optional per user and can be required per organization. Recovery
  codes are hashed at rest, one-time, and shown once. Enrollment, disable and
  recovery-code regeneration require the current password and a valid factor.
- WebAuthn passkeys are supported for passwordless sign-in and as a strong
  second factor. Challenges are server-side, one-time and expire after five
  minutes. Passkeys can be registered or removed only after password
  re-authentication.
- Sensitive actions (platform lifecycle changes and tenant SMTP changes)
  require a short-lived step-up token bound to the current session. A step-up
  token is never accepted from another user, organization or session.
- Password reset, email verification, invitation and security notifications are
  written to a durable outbox in the same transaction as the business change.
  `python -m app.tasks.cli run email-outbox` retries delivery with backoff.
- Each tenant can configure an SMTP relay and sender identity. SMTP passwords
  are encrypted at rest, never returned by the API, and used only by the
  delivery worker. Outbox messages carry a stable `Message-ID` across retries
  so receiving providers can de-duplicate.
- Active sessions can be listed and revoked individually from the security
  panel. Revoking the current session clears the refresh and CSRF cookies.
- All request bodies and query parameters are validated with Pydantic.
- Errors never expose stack traces, SQL or credentials.
- Baseline security headers, trusted hosts, CORS allow-listing and request id
  correlation are enabled.

See [`docs/SECURITY.md`](docs/SECURITY.md) for the full model and production
checklist.

## Deployment

The deployment target is a cPanel-style host:

1. Run `deploy/cpanel/audit_host.py` on the target host and fix every failure.
2. Build the frontend with `deploy/cpanel/build_frontend.sh --api-url ...` and
   upload `frontend/dist` contents to `public_html`.
3. Deploy `backend/` as a cPanel Python application using
   `passenger_wsgi.py` (ASGI wrapped with `a2wsgi`) and run
   `deploy/cpanel/check_env.py`.
4. Run `alembic upgrade head` from the cPanel Python environment.
5. Configure `EMAIL_TRANSPORT=smtp`, `WEBAUTHN_RP_ID`, `WEBAUTHN_ORIGIN`,
   exact CORS/hosts and database grants.
6. Install `deploy/cpanel/cron.example` with `run_task.sh`; it covers email,
   connectors, Canary, alerts, inbox, approvals, ML, retention and permission
   sync with overlap protection.
7. Run `deploy/cpanel/smoke_test.py` with a real owner account and record the
   results.

Exact commands, `.htaccess` rules, CORS layout, backup/restore and rollback
steps are in [`docs/LAYER_16_CPANEL_DEPLOYMENT.md`](docs/LAYER_16_CPANEL_DEPLOYMENT.md).
Actual cPanel deployment is **BLOCKED** until a host is available.

For a VPS or container host, run `uvicorn app.main:app` behind nginx with the
same environment variables and serve `frontend/dist` as static files.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Development guide](docs/DEVELOPMENT.md)
- [Deployment guide](docs/DEPLOYMENT.md)
- [Security model](docs/SECURITY.md)
- [Master milestone audit](docs/MASTER_MILESTONE_AUDIT.md)
- [Database schema](docs/DATABASE_SCHEMA.md)
- [API reference](docs/API_REFERENCE.md)
- [Connector platform](docs/CONNECTORS.md)
- [Canary historian integration](docs/CANARY_INTEGRATION.md)
- [ML intelligence engine](docs/ML_INTELLIGENCE.md)
- [Testing](docs/TESTING.md)
- [Layer 16 cPanel deployment guide](docs/LAYER_16_CPANEL_DEPLOYMENT.md)
- [Layer 16 deployment report](docs/LAYER_16_DEPLOYMENT_REPORT.md)
- [cPanel deployment checklist](docs/DEPLOYMENT_CPANEL.md)
- [Backup and recovery](docs/BACKUP_AND_RECOVERY.md)
- [Known limitations](docs/KNOWN_LIMITATIONS.md)
- [Layer 05A security report](docs/LAYER_05A_SECURITY_REPORT.md)
- [Layer 05B security report](docs/LAYER_05B_SECURITY_REPORT.md)
- [Layer 06 production readiness](docs/LAYER_06_PRODUCTION_READINESS.md)

## Current limitations

- Email delivery is wired through the durable outbox, but the default transport
  is `console`. Production must set `EMAIL_TRANSPORT=smtp` and the SMTP settings,
  then run the `email-outbox` cron task every minute. Delivery is at-least-once;
  a provider timeout after acceptance can produce a duplicate.
- The settings screen wires members, invitations, roles, connections, MFA,
  passkeys, active sessions, tenant email/branding and platform administration.
- Login, registration, reset, verification, invitation, MFA, passkey and refresh
  endpoints are rate limited in MySQL; repeated failures lock the account with
  capped backoff. A reverse-proxy/WAF limit is still recommended at the edge.
- TOTP MFA, recovery codes, WebAuthn passkeys and step-up authentication are
  implemented. Passkey support requires a compatible browser and correctly
  configured `WEBAUTHN_RP_ID` / `WEBAUTHN_ORIGIN`.
- The production entry bundle is ~456 kB; route-level code splitting is in
  place, with settings as the largest route chunk (~42 kB).
- LLM providers call vendor APIs through a provider-neutral gateway with
  per-tenant configuration, default routing, fallback, usage and cost records.
  Live vendor verification still requires real API credentials.
- CSV, signed webhooks, Canary Labs historian polling, configurable REST JSON
  polling, email, Teams, Slack, WhatsApp Business, ERP, CRM, custom
  manufacturing, OPC-UA and MQTT connectors are implemented. Vendor-specific
  contracts should be verified against each customer environment before
  production use.
- REST polling rejects private and link-local destinations by default. Set
  `CONNECTOR_ALLOW_PRIVATE_NETWORKS=true` only in a controlled development or
  on-premise network.
- The Layer 06 ML engine is implemented: assessment, anomaly detection,
  forecasting, drift, findings, feedback, model registry, artifact checksums and
  queued training. Supervised classifiers remain gated until the verified label
  pipeline exists; drift is monitoring only and does not auto-retrain.
- Isolation Forest anomaly rates are unlabelled and must not be read as
  precision/recall. `ML_TRAINING_MAX_SECONDS` is a worker budget, not a hard
  preemption of an in-process scikit-learn fit.
- ML artifacts under `ML_ARTIFACT_PATH` must be outside the public web root,
  permission-restricted and backed up with MySQL. Tampered artifacts are
  rejected by SHA-256 verification.
- Agents and workflows are implemented. Intelligence and memory remain
  contract layers.
- Retention policies, alert rules, approval expiry, provider health, ML anomaly
  scans and audit export are implemented as cron tasks and API surfaces.
- Audit events are persisted and readable. Connector create, connect,
  disconnect, secret rotation, run completion and quarantine discard emit audit
  records; not every legacy mutation does yet.
- Hard deletion of an organization that already has core records is not
  supported because of MySQL's multiple-cascade-path limitation. Use
  `is_active`/archival or an explicit retention job.
- MySQL is the only supported database; settings reject other dialects.
