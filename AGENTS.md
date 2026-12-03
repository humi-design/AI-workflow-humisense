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
cd backend && .venv/bin/python -m pytest          # 63 tests, real MySQL
cd backend && .venv/bin/ruff check .
cd backend && .venv/bin/alembic upgrade head
cd frontend && npm test                           # 22 tests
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
  and truncate tables between tests. Override with `TEST_DATABASE_URL`.
- Tenant IDs are never read from headers. Use `Principal.organization_id` and
  pass it to repositories; every repository call requires it.
- No authentication endpoints exist. Do not add fake auth.
- Frontend API base URL is `VITE_API_BASE_URL` (default `/api/v1`); Vite proxies
  `/api` to port 8000 in development. `npm run build` runs `tsc -b` first.
- `Makefile` targets wrap the common workflows (`make help`).
- cPanel deployment uses `backend/passenger_wsgi.py` with `a2wsgi`.
