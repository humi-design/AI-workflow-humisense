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
cd backend && .venv/bin/python -m pytest          # 91 tests, real MySQL
cd backend && .venv/bin/ruff check .
cd backend && .venv/bin/alembic upgrade head
cd frontend && npm test                           # 25 tests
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
  `TEST_DATABASE_URL`. The suite is 91 backend + 25 frontend tests.
- MySQL cannot drop an index that backs a foreign key; the Layer 02 migration
  disables FK checks while dropping tables during downgrade.
- Tenant IDs are never read from headers. Data routes use `PrincipalDep`
  (verified bearer JWT) and pass `Principal.organization_id` to services and
  repositories; every repository call requires it.
- Layer 02 adds 25 core entities across `models/{identity,people,integration,
  work,collaboration,industrial,operations}.py`. Migration head is
  `e0c97c9772f2`. Repositories hide soft-deleted rows automatically.
- Layer 04 adds `models/ingestion.py` (`ConnectorRun`, `ConnectorDelivery`,
  `ConnectorQuarantine`) and extends `Connector` with encrypted credentials,
  webhook key/secret, health and failure counters.
- Connector framework: `app/connectors/base.py` defines the stateless
  `ConnectorDefinition` contract and `ConnectorRegistry`; `bootstrap.py`
  registers one adapter per `ConnectorType`. CSV and signed webhooks are
  operational. Email, Teams, Slack, WhatsApp Business, Canary Labs, ERP, CRM,
  custom manufacturing, REST, OPC-UA, MQTT and generic sources are prepared
  interfaces that return `501`.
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
  Connections tab reads `/connectors` when a session token exists and falls
  back to labelled demo rows otherwise.
- Services validate referenced foreign keys against the caller's organization
  before writing. Keep that check when adding new relations.
- No login endpoints exist. Do not add fake auth; use the JWT primitives and
  `get_principal` dependency.
- Frontend API base URL is `VITE_API_BASE_URL` (default `/api/v1`); Vite proxies
  `/api` to port 8000 in development. `npm run build` runs `tsc -b` first.
- The console shell lives in `src/components/layout` and `src/components/shell`;
  routes are `/`, `/inbox`, `/production`, `/copilot`, `/workforce`,
  `/companion`, `/settings`. Domain screens fall back to labelled demo fixtures
  when no access token is present; health/meta always use the live API. Never
  add an organization header or fake sign-in.
- `Makefile` targets wrap the common workflows (`make help`).
- cPanel deployment uses `backend/passenger_wsgi.py` with `a2wsgi`.
