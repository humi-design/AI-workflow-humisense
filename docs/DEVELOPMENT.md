# Development guide

## Setup

Follow [README quick start](../README.md#quick-start). The short version:

```bash
docker compose up -d mysql

cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload --port 8000

cd ../frontend
npm install
cp .env.example .env
npm run dev
```

## Commands

| Task | Command |
| --- | --- |
| API with reload | `cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000` |
| Web console | `cd frontend && npm run dev` |
| Backend tests | `cd backend && .venv/bin/python -m pytest` |
| Single test | `cd backend && .venv/bin/python -m pytest tests/test_health.py -k ready` |
| Frontend tests | `cd frontend && npm test` |
| Frontend watch | `cd frontend && npm run test:watch` |
| Browser E2E | `cd frontend && npx playwright install chromium && npx playwright test` |
| Typecheck | `cd frontend && npm run typecheck` |
| Backend lint | `cd backend && .venv/bin/ruff check .` |
| Lint autofix | `cd backend && .venv/bin/ruff check . --fix` |
| Apply migrations | `cd backend && .venv/bin/alembic upgrade head` |
| New migration | `cd backend && .venv/bin/alembic revision --autogenerate -m "message"` |

The Makefile wraps the common ones: `make help`.

## Backend conventions

### Layering

- `api` translates HTTP to service calls. No SQL, no business rules.
- `services` own transactions and business decisions.
- `repositories` own queries and always take `organization_id`.
- `models` are persistence structures; `schemas` are API contracts. Do not
  return ORM objects from routes; map to a schema.
- `core` holds settings, logging, errors and middleware. It must not import
  feature modules.
- Capability modules (`llm`, `agents`, …) depend on `core`, `schemas`, `database`
  and `security`, never on `api`.

### Errors

Raise a subclass of `AppError` for expected failures:

```python
from app.core.errors import NotFoundError

raise NotFoundError("Asset not found.", details={"asset_id": asset_id})
```

Let unexpected exceptions bubble to the global handler. Do not catch and return
`500` manually, and never include exception text in a response.

### Settings

Add new configuration to `Settings` in `app/core/config.py`, document it in
`.env.example` and the README table, and give it a safe default where possible.
Secrets must use `SecretStr`. List values need `NoDecode` plus the shared
validator.

### Tenancy

Every business table carries `organization_id`. Every repository method takes
it explicitly. Never accept it from a header. Data routes use `PrincipalDep`,
which verifies the bearer JWT, loads the server-side session and active
membership, and exposes `principal.organization_id`. Tokens come from
`POST /api/v1/auth/register` or `POST /api/v1/auth/login`; tests should use the
auth API or create a session row deliberately.

### Logging

Use module-level `logging.getLogger(__name__)` and structured `extra` fields:

```python
logger.info("asset_imported", extra={"organization_id": organization_id, "count": count})
```

Do not log tokens, credentials, password hashes or full payloads.

## Adding an endpoint

1. Add schemas in `app/schemas/<feature>.py`.
2. Add a service in `app/services/<feature>.py`.
3. Add a repository method in `app/repositories/<feature>.py` if data is needed.
4. Add a router in `app/api/v1/endpoints/<feature>.py`.
5. Include the router in `app/api/v1/router.py`.
6. Add API tests and service/repository tests.

Skeleton:

```python
# app/api/v1/endpoints/assets.py
from fastapi import APIRouter

from app.api.deps import DbSessionDep, PrincipalDep
from app.schemas.asset import AssetRead
from app.services.assets import AssetService

router = APIRouter(prefix="/assets", tags=["assets"])


@router.get("/{asset_id}", response_model=AssetRead)
async def get_asset(
    asset_id: str, principal: PrincipalDep, session: DbSessionDep
) -> AssetRead:
    return await AssetService(session).get(
        organization_id=principal.organization_id, asset_id=asset_id
    )
```

`DbSessionDep` and `PrincipalDep` are available in `app/api/deps.py`.
`PrincipalDep` verifies the bearer JWT; never accept a tenant id from a header
or request body. `AdminPrincipalDep` additionally requires the `admin` claim.

## Adding a model and migration

```python
# app/models/asset.py
from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class Asset(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "assets"

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(160))
```

Export it in `app/models/__init__.py`, then:

```bash
cd backend
alembic revision --autogenerate -m "add assets"
# Review alembic/versions/<file>.py before applying.
alembic upgrade head
```

Always review autogenerated migrations. MySQL may need explicit server defaults
and index names, and destructive changes require a backup plan.

## Connector conventions

- Add an adapter in `app/connectors/<source>_connector.py`; subclass
  `ConnectorDefinition`, set `key`, `connector_type`, `config_model`,
  capabilities and credential fields, then register it in `bootstrap.py`.
- Adapters are stateless. Read tenant-specific values from `ConnectorContext`;
  never store them on `self`.
- Put non-secret settings in a Pydantic config model with `extra="forbid"`.
  Put secrets in `credentials` or `webhook_secret`; the service encrypts them.
- `receive`/`fetch` return `RawRecord` values. `normalize` maps them to
  `NormalizedRecord`; `validate` rejects missing title/source/id or bad time.
- Do not bypass `ConnectorIngestionService`: it owns delivery idempotency,
  source events, work-item creation, quarantine and retries.
- API schemas must never include credential values. Expose `has_credentials`
  and `has_webhook_secret` booleans instead.
- Public webhook receivers must verify an HMAC over the raw body and reject
  stale timestamps. Never trust tenant headers on that path.
- `python-multipart` is required for CSV upload routes.
- Run `python -m app.tasks.cli run connector-retry` from cron in deployed
  environments.

## Frontend conventions

- Server state goes through TanStack Query, not `useEffect` + `fetch`.
- Add API functions in `src/lib/api/*.ts` and types in `types.ts`.
- Query keys are namespaced objects (`systemKeys`); keep them stable.
- UI primitives follow shadcn/ui patterns in `src/components/ui`; compose them
  instead of restyling raw elements.
- Design tokens live in `src/index.css`; use semantic classes
  (`bg-background`, `text-muted-foreground`) instead of hex values.
- The API base URL is `VITE_API_BASE_URL`. It is baked in at build time.
- Keep components presentational where possible so they can be tested without
  a network or query client.

Add a shadcn component using the CLI (requires network access):

```bash
cd frontend
npx shadcn@latest add dialog
```

Then review the generated file against the existing style.

## Testing

### Backend

- Tests run against real MySQL 8; SQLite is not supported by design.
- `tests/conftest.py` ensures the test schema exists, runs `alembic upgrade
  head`, and deletes all registered tables between tests in dependency order.
- The Layer 02 suite covers the 25-entity schema, task lifecycle transitions,
  AI execution separation, approval decisions/results, soft deletion, JSON
  payloads, per-tenant uniqueness and API-level cross-tenant isolation.
- The Layer 04 suite covers the connector registry, encrypted credentials,
  CSV ingestion, signed webhook ingestion, idempotent replay, quarantine
  retry/discard, retry backoff and prepared-adapter `501` behaviour.
- Override the default test URL with `TEST_DATABASE_URL`.
- Prefer API-level tests for contracts and repository tests for tenant
  isolation. Avoid mocks; the suite exercises real drivers and SQL.
- Async tests run in auto mode (`asyncio_mode = "auto"`).

### Frontend

- Vitest + Testing Library.
- The API client test starts a real Node HTTP server; no fetch mocking.
- Component tests render presentational components with explicit props.
- `src/test/setup.ts` registers jest-dom matchers and cleanup.

### Before opening a pull request

```bash
cd backend && .venv/bin/ruff check . && .venv/bin/python -m pytest  # 127 tests
cd frontend && npm run lint && npm run typecheck && npm test && npm run build  # 27 tests
cd frontend && npx playwright test  # 2 browser tests; starts both servers
```

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `greenlet` import error | Async SQLAlchemy extra missing | `pip install "sqlalchemy[asyncio]"` |
| `cryptography package is required` | MySQL 8 auth plugin | `pip install "pymysql[rsa]"` |
| Settings fail parsing `CORS_ORIGINS` | pydantic-settings JSON decoding | Use the `NoDecode` annotation already in `config.py` |
| Tests cannot create `humisense_test` | User lacks CREATE privilege | Create the schema as admin and grant privileges |
| `Access denied` in tests | Wrong `TEST_DATABASE_URL` | Check user, password and schema |
| `alembic: command not found` | Virtualenv not active | Use `.venv/bin/alembic` or activate the venv |
| Vite fails to start | Port 5173 in use | Stop the other process; `strictPort` is enabled |
| API health shows MySQL unavailable | Container not ready or wrong URL | `docker compose ps`, then retry |
| `esbuild` install script blocked | npm install-scripts policy | Approve/rebuild `esbuild` or run `npm rebuild esbuild` |
| Browser CORS error | Direct API calls without proxy | Use the Vite proxy locally or add the origin to `CORS_ORIGINS` |

## Style

- Python: Ruff with `E`, `F`, `I`, `B`, `UP`, `ASYNC`; line length 100.
- TypeScript: strict mode, no unused locals or parameters, explicit `type`
  imports.
- Prefer small modules and composition over inheritance.
- Comments explain why, not what. Remove changelog-style comments.
