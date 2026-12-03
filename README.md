# Humisense Brain

Industrial AI Operating System — foundation release.

Humisense Brain is a modular monolith for industrial intelligence: a typed React
console, a hardened FastAPI service, MySQL 8 persistence with migrations, a
provider-independent LLM gateway, and a deployment shape that fits a
cPanel-style host.

This release establishes the platform layer. It intentionally contains no
business features, no fake authentication and no seeded credentials.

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
│   │   ├── models/          SQLAlchemy models
│   │   ├── schemas/         Pydantic contracts
│   │   ├── repositories/    organization-scoped data access
│   │   ├── services/        business services
│   │   ├── security/        password, JWT and tenant primitives
│   │   ├── connectors/      external system contracts (scaffold)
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
composite unique key `(organization_id, email)`.

## Tests and quality gates

```bash
# Backend: 63 tests against real MySQL 8 (schema is migrated automatically).
cd backend && .venv/bin/python -m pytest

# Backend lint.
cd backend && .venv/bin/ruff check .

# Frontend: 22 tests (Vitest + Testing Library, real HTTP server for the client).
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
| Tests pass | `pytest` and `npm test` | 63 + 22 passing |
| README setup | follow this document | reproducible |

## API surface

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Service identity and links |
| `GET` | `/api/v1/health` | Aggregate health with dependency checks |
| `GET` | `/api/v1/health/live` | Liveness probe (process only) |
| `GET` | `/api/v1/health/ready` | Readiness probe (returns `503` when degraded) |
| `GET` | `/api/v1/meta` | Version, environment and module registry |
| `GET` | `/docs` | OpenAPI UI (when enabled) |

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

## Configuration

Settings live in `backend/app/core/config.py` and are validated at startup.
`backend/.env` is loaded automatically; never commit it.

| Variable | Required | Notes |
| --- | --- | --- |
| `SECRET_KEY` | yes | At least 32 characters. Generate with `secrets.token_urlsafe(48)` |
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
| `connectors` | Industrial and enterprise system adapters |
| `intelligence` | Domain insight engines |
| `llm` | Provider-neutral model gateway |
| `ml` | Feature and model runtime |
| `agents` | Agent specifications and runtime |
| `workflows` | Durable orchestration |
| `memory` | Namespaced organizational memory |
| `tasks` | Cron jobs and CLI runner |

`connectors`, `intelligence`, `ml`, `agents`, `workflows` and `memory` are
contract scaffolds in this release. They are deliberately not implemented.

## Security

- No secrets in source control; `.env` files are ignored.
- No fake authentication and no auth endpoints yet.
- Organization scope is never read from `X-Organization-Id` or similar
  headers. It must come from a verified credential.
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
  primitives exist.
- LLM providers validate configuration but do not call vendor APIs yet.
- Connectors, intelligence, ML, agents, workflows and memory are contracts.
- No rate limiting or audit log persistence yet.
- MySQL is the only supported database; settings reject other dialects.
