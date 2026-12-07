# Layer 06 — production readiness

This layer closes the operational gaps found in the 05A–05E audit. It adds real
tenant-scoped features, not placeholders or simulated responses.

## Implemented capabilities

| Area | Implementation | Verification |
| --- | --- | --- |
| Industrial aggregation | `GET /api/v1/industrial-tags/{tag_id}/aggregate` with bounded `start`/`end` and fixed time buckets | `tests/test_layer06_platform.py` |
| AI provider platform | Provider CRUD, encrypted API keys, completion endpoint, usage ledger and tenant isolation | `tests/test_layer06_platform.py` |
| Agent runtime | Tenant agent definitions, bounded tool allow-lists, recorded runs and steps | `tests/test_layer06_platform.py` |
| Workflows | Definitions, ordered runs, agent/tool steps and approval gates | `tests/test_layer06_platform.py` |
| ML | Statistical baseline and trend training, model registry, prediction history and model health | `tests/test_layer06_platform.py` |
| Retention | Per-tenant retention policies and dry-run/execute tasks | `tests/test_layer06_platform.py` |
| Alert rules | Rule CRUD, event generation and acknowledgement | `tests/test_layer06_platform.py` |
| Audit integrity | SHA-256 hash chain, manifest exports and content recomputation during verification | `tests/test_layer06_platform.py` |
| Operations health | Database, scheduled tasks, connectors and LLM provider checks | live `/api/v1/health/operations` |
| Live console data | Home, search, copilot and companion use API data; no frontend demo fallback | `frontend/src/**/*.test.tsx` |
| Real AI companion | Prompts call the authenticated provider-neutral completion endpoint | `companion-conversation.test.tsx` |
| Workflow console | Agent roster, run history and workflow definitions with run action | frontend build and typecheck |

## Audit hash chain

Every audit event stores `previous_hash` and `event_hash`. Verification reloads
the tenant chain, checks the link, recomputes each event hash from persisted
fields and reports the first broken event. Timestamps are stored at whole-second
precision and forced to increase within a tenant so chain order never depends on
random UUIDs.

`GET /api/v1/audit-events/verify` returns:

```json
{"valid": true, "checked": 12, "last_hash": "..."}
```

A mismatch returns `valid: false`, `broken_event_id` and `reason`
(`previous_hash_mismatch` or `event_hash_mismatch`).

## Verification commands

```bash
cd backend
.venv/bin/ruff check .
.venv/bin/pytest -q
DATABASE_URL='mysql+aiomysql://humisense:humisense_dev_pw@127.0.0.1:3306/humisense_test?charset=utf8mb4' .venv/bin/alembic downgrade base
DATABASE_URL='mysql+aiomysql://humisense:humisense_dev_pw@127.0.0.1:3306/humisense_test?charset=utf8mb4' .venv/bin/alembic upgrade head

cd ../frontend
npm run lint
npm run typecheck
npm test
npm run build
```

## Operational notes

- The audit chain validates events written by this implementation. Events
  created before the content-verification fix in a development database must be
  reseeded or exported and re-ingested.
- `/health/operations` stays `503` until at least one scheduled task has
  succeeded for the environment. Run `python -m app.tasks.cli run db-check`
  after a fresh database reset.
- Connector, LLM and ML writes remain tenant-scoped from the signed session;
  request headers never select an organization.
