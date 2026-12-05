# Humisense Brain

Industrial AI Operating System — foundation release.

Humisense Brain is a modular monolith for industrial intelligence: a typed React
console, a hardened FastAPI service, MySQL 8 persistence with migrations, a
provider-independent LLM gateway, and a deployment shape that fits a
cPanel-style host.

This release establishes the platform layer, the Layer 02 core data
foundation (25 tenant-scoped entities for industrial operations, work intake,
AI activity, approvals, connected systems, telemetry and knowledge), the React
operating shell, and the Layer 04 connector platform. CSV upload and signed
webhooks are operational; Email, Microsoft Teams, Slack, WhatsApp Business,
Canary Labs, ERP, CRM, custom manufacturing, REST, OPC-UA, MQTT and generic
adapters are prepared interfaces. It contains no fake authentication and no seeded credentials.

## Stack

| Layer | Technology |
| --- | --- |
| Frontend | React 19, Vite 7, TypeScript 5.9, Tailwind CSS 4, shadcn/ui, React Router 7, TanStack Query 5 |
| Backend | Python 3.11+, FastAPI, Pydantic 2, SQLAlchemy 2 (async), Alembic |
| Database | MySQL 8 (utf8mb4) |
| AI | Provider-independent contracts for OpenAI, Anthropic Claude and Groq |
| ML | Python, pandas, NumPy, scikit-learn (lazy-loaded by future implementations) |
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
│   │   ├── security/        password, JWT and tenant primitives
│   │   ├── connectors/      connector contracts, registry, CSV and webhook adapters
│   │   ├── intelligence/    insight engine contracts (scaffold)
│   │   ├── llm/             provider-independent LLM gateway
│   │   ├── ml/              model contracts (scaffold)
│   │   ├── agents/          agent contracts (scaffold)
│   │   ├── workflows/       workflow contracts (scaffold)
│   │   ├── memory/          memory store contracts (scaffold)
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

## Frontend console

The console is a Vite + React + TypeScript SPA with a persistent operating
shell:

| Route | Surface |
| --- | --- |
| `/` | Morning briefing, today's work, approvals, line health and agent activity |
| `/inbox` | Unified work queue with search, source/status/priority filters and manual capture |
| `/production` | Asset hierarchy, line health, anomalies and shift output |
| `/copilot` | Grounded industrial copilot conversation with visible context and guardrails |
| `/workforce` | Agent roster, capacity and governance boundaries |
| `/companion` | Full-page companion conversation |
| `/settings` | Organization, access, connections, notifications, appearance and platform health |

Without a session token, domain surfaces use explicitly labelled demo fixtures.
Health and service metadata are always read from the API. When a valid session
token exists, the same screens read tenant-scoped API data; the shell never
trusts an organization id from a request header.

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

The initial migration creates `organizations` and `users`, including the
composite unique key `(organization_id, email)`. The Layer 02 migration
(`1fb9c7ca781d`) adds the core data architecture: roles, permissions,
departments, employees, connectors, connected accounts, source events, work
items, tasks, AI executions, approvals, conversations, messages, documents,
production lines, machines, industrial tags, sensor readings, anomalies,
recommendations, audit events, notifications and knowledge records.

## Tests and quality gates

```bash
# Backend: 91 tests against real MySQL 8 (schema is migrated automatically).
cd backend && .venv/bin/python -m pytest

# Backend lint.
cd backend && .venv/bin/ruff check .

# Frontend: 25 tests (Vitest + Testing Library, real HTTP server for the client).
cd frontend && npm test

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
| Tests pass | `pytest` and `npm test` | 91 + 25 passing |
| README setup | follow this document | reproducible |

## API surface

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Service identity and links |
| `GET` | `/api/v1/health` | Aggregate health with dependency checks |
| `GET` | `/api/v1/health/live` | Liveness probe (process only) |
| `GET` | `/api/v1/health/ready` | Readiness probe (returns `503` when degraded) |
| `GET` | `/api/v1/meta` | Version, environment and module registry |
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
| `GET` | `/api/v1/audit-events` | Tenant audit trail |
| `GET/PATCH` | `/api/v1/notifications` | Caller's notifications |
| `GET/POST` | `/api/v1/roles`, `/api/v1/permissions` | Access catalogue (tenant admin; global permissions need `superadmin`) |
| `GET` | `/docs` | OpenAPI UI (when enabled) |

Every path except `/`, health, meta, docs, the static connector catalog and
the HMAC-authenticated webhook receiver requires `Authorization: Bearer <JWT>`.
The organization is read from the verified token; `X-Organization-Id` and
similar headers are ignored.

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
| Tenancy and access | Organization, User, Role, Permission, UserRole |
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

All data routes are tenant-scoped from a verified JWT. There is no login
endpoint yet, so tokens must be issued by the authentication slice when it
lands; tests issue signed tokens directly.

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
  field mapping) and `webhook` (unguessable URL key plus HMAC-SHA256 signature
  over the raw body, replay window and JSON validation).
- **Prepared interfaces**: `email`, `teams`, `slack`, `whatsapp_business`,
  `canary`, `erp`, `crm`, `custom`, `rest`, `opcua`, `mqtt` and `other`. They
  define configuration and credential fields but return `501` until a real
  vendor adapter is built and tested.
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

## Configuration

Settings live in `backend/app/core/config.py` and are validated at startup.
`backend/.env` is loaded automatically; never commit it.

| Variable | Required | Notes |
| --- | --- | --- |
| `SECRET_KEY` | yes | At least 32 characters. Generate with `secrets.token_urlsafe(48)` |
| `CONNECTOR_ENCRYPTION_KEY` | no | Optional dedicated key for connector credentials; falls back to `SECRET_KEY` |
| `DATABASE_URL` | yes | Must be `mysql+aiomysql://...` targeting MySQL 8 |
| `ENVIRONMENT` | no | `local`, `test`, `staging`, `production` |
| `DEBUG` | no | Must be `false` in production |
| `CORS_ORIGINS` | no | Comma-separated or JSON array of exact origins |
| `ALLOWED_HOSTS` | no | Comma-separated host allow-list |
| `LOG_LEVEL` / `LOG_FORMAT` | no | `LOG_FORMAT=json` in production |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | no | Connection pool sizing |
| `DB_REQUIRE_ON_STARTUP` | no | Set `true` to fail fast when MySQL is down |
| `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GROQ_API_KEY` | no | Provider credentials; no provider is called at boot |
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
| `security` | Argon2 hashing, JWT, explicit tenant context |
| `connectors` | Connector registry, credential encryption, CSV/webhook ingestion, quarantine and retries |
| `intelligence` | Domain insight engines |
| `llm` | Provider-neutral model gateway |
| `ml` | Feature and model runtime |
| `agents` | Agent specifications and runtime |
| `workflows` | Durable orchestration |
| `memory` | Namespaced organizational memory |
| `tasks` | Cron jobs and CLI runner |

`intelligence`, `ml`, `agents`, `workflows` and `memory` are contract scaffolds
in this release. `connectors` implements the shared framework plus operational
CSV and webhook adapters; the remaining source adapters are prepared interfaces.

## Security

- No secrets in source control; `.env` files are ignored.
- No fake authentication and no login endpoints yet. Data routes require a
  signed bearer token and reject missing/invalid credentials with `401`.
- Organization scope is never read from `X-Organization-Id` or similar
  headers. It comes only from the verified token.
- All request bodies and query parameters are validated with Pydantic.
- Errors never expose stack traces, SQL or credentials.
- Baseline security headers, trusted hosts, CORS allow-listing and request id
  correlation are enabled.

See [`docs/SECURITY.md`](docs/SECURITY.md) for the full model and production
checklist.

## Deployment

The deployment target is a cPanel-style host:

1. Build the frontend with `npm run build` and upload `frontend/dist` to
   `public_html`.
2. Deploy `backend/` as a cPanel Python application using
   `passenger_wsgi.py` (ASGI wrapped with `a2wsgi`).
3. Run `alembic upgrade head` from the cPanel Python environment.
4. Configure environment variables and grant MySQL privileges.
5. Add cron entries that call `python -m app.tasks.cli run <task>`.

Exact commands, `.htaccess` rules, CORS layout and rollback steps are in
[`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

For a VPS or container host, run `uvicorn app.main:app` behind nginx with the
same environment variables and serve `frontend/dist` as static files.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Development guide](docs/DEVELOPMENT.md)
- [Deployment guide](docs/DEPLOYMENT.md)
- [Security model](docs/SECURITY.md)

## Current limitations

- Authentication and user management endpoints are not implemented. Only
  primitives exist; data routes need a token from the future auth slice. The
  console therefore runs in labelled demo mode until sign-in lands.
- LLM providers validate configuration but do not call vendor APIs yet.
- CSV and signed webhooks are operational. Email, Teams, Slack, WhatsApp
  Business, Canary Labs, ERP, CRM, custom manufacturing and REST connectors are
  prepared interfaces and return `501` until vendor adapters are implemented
  and tested.
- Intelligence, ML, agents, workflows and memory are contracts.
- Audit events are persisted and readable. Connector create, connect,
  disconnect, secret rotation, run completion and quarantine discard emit audit
  records; not every legacy mutation does yet.
- Hard deletion of an organization that already has core records is not
  supported because of MySQL's multiple-cascade-path limitation. Use
  `is_active`/archival or an explicit retention job.
- MySQL is the only supported database; settings reject other dialects.
