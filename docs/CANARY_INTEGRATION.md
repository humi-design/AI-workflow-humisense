# Canary Labs historian integration

Layer 05 connects Humisense Brain to the Canary Labs Views Read API 21.4. It is
read-only: Humisense never writes to a historian, PLC or machine.

The integration has three adapters and one shared data path:

| Adapter key | Purpose | Production |
| --- | --- | --- |
| `canary` | Real Canary Views Read API over HTTPS | Yes |
| `canary_simulated` | Deterministic local/demo historian | No. Rejected when `ENVIRONMENT=production`. |

Simulated readings are stored with `data_origin = SIMULATED`, `source =
canary-simulated`, and `metadata_json.simulated = true`. The UI labels every
simulated connection and result. A simulated reading is never presented as a
real plant measurement.

## What the integration does

1. Tests authentication, reachability and license status.
2. Discovers virtual views, tag nodes, assets and tag metadata.
3. Stores discovered tags without selecting or mapping them automatically.
4. Maps tags to the organization's machines and production lines with validated
   foreign keys.
5. Synchronizes historical or aggregate readings into `sensor_readings`.
6. Polls Canary live-data tokens and stores new points with the same quality and
   idempotency rules.
7. Computes freshness (`LIVE`, `DELAYED`, `STALE`, `MISSING`) from the source
   timestamp, never from Humisense ingestion time.
8. Exposes integration health, synchronization state and errors.

## Canary Read API methods used

| Method | Use |
| --- | --- |
| `getUserToken`, `revokeUserToken` | Windows-account authentication, cached for less than five minutes |
| `getTimeZones` | Historian time-zone metadata |
| `browseNodes`, `browseTags`, `browseStatus` | Tag hierarchy discovery |
| `getVirtualViews` | View discovery |
| `getAssetTypes`, `getAssetTypeTags`, `getAssetInstances` | Asset discovery |
| `getTagProperties` | Units, data type, asset type and asset instance |
| `getTagData`, `getTagData2` | Historical values, aggregates and continuation pages |
| `getAggregates`, `getQualities` | Aggregate names and quality labels |
| `getLiveDataToken`, `getLiveData`, `revokeLiveDataToken` | Live values |

Authentication modes:

- **Access token (recommended):** administrator-created Canary access token,
  sent as `Authorization: Bearer …`.
- **Windows account:** `getUserToken`; the returned user token is cached in
  memory and refreshed on `BadUserToken`.
- **Anonymous:** only where the historian explicitly allows it.

Canary tokens expire after five minutes of inactivity. Humisense caches user
tokens for at most 295 seconds and refreshes live tokens before polling.

## Database tables

Migration revision: `d1a2b3c4d5e6`.

| Table | Purpose |
| --- | --- |
| `canary_assets` | Discovered views, asset types and instances |
| `canary_tags` | Discovered tags, metadata, selection, mapping and freshness |
| `canary_sync_states` | Checkpoint, schedule, lock and last error per connection |
| `canary_health_records` | Authentication, reachability and license checks |
| `canary_live_sessions` | Encrypted live-data token and continuation state |
| `canary_mapping_events` | Audited mapping history with actor and source |

Readings are written to the existing `sensor_readings` table. The Canary source
identity is `(organization_id, tag_id, source, source_reading_id)` and is unique, so a
replayed synchronization inserts no duplicate points.

Quality mapping:

| Canary quality | Stored category |
| --- | --- |
| `Good` / `OK` / `Normal` | `GOOD` |
| `No Data` / `Missing` / `Not Connected` | `MISSING`; no reading row is created |
| `Bad` / `Fail` / `Out of range` | `BAD` |
| `Uncertain` / `Questionable` / `Partial` | `UNCERTAIN` |
| Unknown vendor code | `UNKNOWN`; never silently treated as good |

Missing points are counted in `records_missing` and update the tag to `MISSING`.
They are never converted to zero. Bad and uncertain points are preserved with
their original code and description.

## API endpoints

All routes are under `/api/v1/canary`. Tenant identity comes from the
authenticated principal, never from a request header or body field.

| Method | Path | Permission |
| --- | --- | --- |
| `POST` | `/connections` | `connector.manage` |
| `GET` | `/connections`, `/connections/{id}`, `/overview` | `connector.read` |
| `POST` | `/connections/{id}/test` | `connector.manage` |
| `GET` | `/connections/{id}/health`, `/health/history` | `connector.read` |
| `POST` | `/connections/{id}/discover` | `connector.manage` |
| `GET` | `/connections/{id}/nodes`, `/assets`, `/tags` | `connector.read` |
| `POST` | `/connections/{id}/tags/select` | `connector.manage` |
| `PATCH` | `/connections/{id}/tags/{tag_id}/mapping` | `connector.manage` |
| `POST` | `/connections/{id}/mapping/auto` | `connector.manage` |
| `GET` | `/tags/{tag_id}/mapping-history` | `connector.read` |
| `GET` | `/connections/{id}/properties`, `/qualities`, `/aggregates` | `connector.read` |
| `POST` | `/connections/{id}/preview`, `/latest` | `connector.read` |
| `POST` | `/connections/{id}/live/start`, `/live/poll`, `/live/stop` | `connector.manage` |
| `GET`, `PATCH` | `/connections/{id}/sync` | `connector.read` / `connector.manage` |
| `POST` | `/connections/{id}/sync/run`, `/sync/pause`, `/sync/resume` | `connector.manage` |

The frontend page is `/canary` and appears in the System section of the
navigation.

## Local setup

Prerequisites: MySQL 8, Python 3.12+, Node 20+, and the backend environment
described in the main README.

```bash
# 1. Backend dependencies and environment
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
# Paste the value into SECRET_KEY in .env.
# Set DATABASE_URL to your MySQL 8 database.

# 2. Schema
alembic upgrade head

# 3. Demo organization and a labelled simulated Canary connection
python -m app.tasks.cli seed-demo
python -m app.tasks.cli seed-canary --scenario mixed --history-hours 6

# 4. API
uvicorn app.main:app --reload --port 8000
```

The seed command is disabled when `ENVIRONMENT=production`.

```bash
# 5. Frontend
cd ../frontend
npm ci
npm run dev
```

Open `http://localhost:5173/canary`. The simulated connection supports
discovery, selection, mapping, historical sync, preview and live polling.

To create a simulated connection through the API:

```bash
curl -X POST http://localhost:8000/api/v1/canary/connections \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Plant historian",
    "site_id": "plant-a",
    "view": "Humisense Demo Plant",
    "path": "HumisenseDemo",
    "auth_method": "anonymous",
    "simulation": true,
    "simulation_scenario": "mixed",
    "historical_window_hours": 24,
    "live_enabled": true
  }'
```

## Real Canary connection

Create the connection in the UI or with the API. Store the access token only in
the create request; the backend encrypts it with `CONNECTOR_ENCRYPTION_KEY` and
never returns it.

```bash
curl -X POST http://localhost:8000/api/v1/canary/connections \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Line 1 historian",
    "base_url": "https://canary.example.com",
    "site_id": "customer-site",
    "view": "Plant",
    "path": "Plant.Line1",
    "auth_method": "access_token",
    "access_token": "replace-with-canary-access-token",
    "tls_verify": true,
    "historical_window_hours": 24,
    "live_enabled": true
  }'
```

Then:

```bash
CONNECTOR_ID=...
curl -X POST "http://localhost:8000/api/v1/canary/connections/$CONNECTOR_ID/test" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
curl -X POST "http://localhost:8000/api/v1/canary/connections/$CONNECTOR_ID/discover" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
curl -X POST "http://localhost:8000/api/v1/canary/connections/$CONNECTOR_ID/tags/select" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"source_tag_ids": ["Plant.Line1.Temperature"], "selected": true}'
curl -X POST "http://localhost:8000/api/v1/canary/connections/$CONNECTOR_ID/sync/run" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `CONNECTOR_ENCRYPTION_KEY` | derived from `SECRET_KEY` in development | Encrypts Canary tokens and credentials |
| `CONNECTOR_ALLOW_PRIVATE_NETWORKS` | `false` | Permit RFC1918/link-local historian targets |
| `CONNECTOR_ALLOW_INSECURE_HTTP` | `false` | Permit plain HTTP historian targets |
| `DATABASE_URL` | local MySQL URL | MySQL 8 connection |
| `ENVIRONMENT` | `local` | `production` disables the simulated adapter |

Keep `CONNECTOR_ALLOW_PRIVATE_NETWORKS=false` unless the historian is reached
through a controlled private network. SSRF validation runs before every request.
Set `CONNECTOR_ALLOW_INSECURE_HTTP=true` only for a trusted on-premises network.

## cPanel cron

The scheduled jobs are registered in `app/tasks/jobs.py`:

| Job | Purpose |
| --- | --- |
| `canary-sync` | Synchronize connections whose checkpoint is due |
| `canary-live-poll` | Poll active live-data contexts |

Add cron entries in cPanel, replacing paths with the account's absolute paths:

```cron
*/5 * * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/humisense/3.12/bin/python -m app.tasks.cli run canary-sync >> /home/USER/logs/canary-sync.log 2>&1
* * * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/humisense/3.12/bin/python -m app.tasks.cli run canary-live-poll >> /home/USER/logs/canary-live-poll.log 2>&1
```

The jobs use the same organization-scoped services as the API. They do not
accept a tenant from the command line.

## Security notes

- Every query is scoped by `organization_id` from the authenticated principal.
- Tag mapping validates that the machine and production line belong to the same
  organization.
- Canary credentials are encrypted at rest and omitted from all API responses.
- Access tokens are never logged. Errors expose a category, status code and
  bounded Canary error strings only.
- The adapter is read-only. `getUserToken`, `revokeUserToken`,
  `getLiveDataToken` and `revokeLiveDataToken` are the only non-read calls.
- Synchronization uses a per-connection lock with an expiry. A second run gets
  `409 Conflict`.
- Live tokens are encrypted in `canary_live_sessions` and revoked on stop.
- Unknown quality codes remain `UNKNOWN`; they are never promoted to `GOOD`.
- The simulated adapter is rejected in production.

## Verification

```bash
cd backend
source .venv/bin/activate
ruff check app tests alembic
pytest -q tests/test_canary_contract.py tests/test_canary_api.py tests/test_canary_connector.py
alembic upgrade head
alembic downgrade -1
alembic upgrade head

cd ../frontend
npm run lint
npm run typecheck
npm test
npm run build
```

## Known limitations

- Real historian verification requires a customer endpoint, credentials and
  license. The automated suite uses documented HTTP fixtures and the simulated
  adapter, not a live customer historian.
- Event APIs (`getEvents`, `getAdhocEvents`) are implemented in the adapter but
  are not yet exposed as work-item ingestion.
- Auto-mapping is exact-match only against machine code or name. It never guesses
  when more than one machine matches.
- Aggregate synchronization is supported when `aggregate_name` and
  `aggregate_interval` are configured on the connection; the default is raw
  data.
