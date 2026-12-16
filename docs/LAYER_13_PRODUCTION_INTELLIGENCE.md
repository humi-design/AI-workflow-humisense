# Production Intelligence (Layer 13)

Production Intelligence is a tenant-scoped analytics and monitoring module for
industrial production. It reads existing industrial telemetry, ML findings,
downtime records, alerts and Copilot investigations. It never invents readings,
OEE, downtime or production counts. Missing, stale and bad-quality data is
reported as such.

## Architecture

```
React /production
    │  authenticated JSON
    ▼
FastAPI /api/v1/production
    │  verified Principal (organization + user + permissions)
    ▼
ProductionIntelligenceService
    │
    ├── SensorReadingRepository  (telemetry, source timestamps, quality)
    ├── ProductionLineRepository / MachineRepository / IndustrialTagRepository
    ├── MLFindingRepository      (existing Layer 06 findings)
    ├── Copilot investigation    (link or create from an alert)
    ├── Task / Notification / Audit services
    └── production_targets / downtime_events / industrial_alerts /
        industrial_alert_rules / production_reports
```

Every query takes `organization_id` from the verified access token. Cross-tenant
machine, line, tag, alert, target, downtime and report IDs return `404`.

## Data model

| Table | Purpose |
| --- | --- |
| `production_targets` | Explicit line or machine target for a metric and period |
| `downtime_events` | Recorded downtime with start/end, reason, reliability and source |
| `industrial_alerts` | Threshold, ML, quality, stale and operational alerts |
| `industrial_alert_rules` | Threshold, range, change and data-quality rules |
| `production_reports` | Generated report with a JSON payload and evidence metadata |

Migration: `backend/alembic/versions/305df85840d1_layer_13_production_intelligence.py`
(revision `305df85840d1`, follows Layer 12 `25498d2347d0`). Its downgrade drops
the tables directly because MySQL refuses to drop an index that backs a foreign
key.

## Metrics and honesty rules

- Production output uses a mapped production-count tag. The default aggregation
  is the delta between the last reading inside the range and the last reading
  before it. If no baseline exists, the first reading inside the range is used.
- Temperature, pressure, motor current, vibration and cycle time use the latest
  source reading with average/current semantics.
- `BAD` and `UNCERTAIN` readings are returned with their quality. Missing
  readings produce `no_data`, never zero.
- Freshness is based on the source timestamp and the tag's
  `stale_after_seconds` metadata or `PRODUCTION_STALE_AFTER_SECONDS`.
- OEE is not fabricated. Utilization is only calculated when reliable downtime
  events exist. Without them, utilization is `unavailable`.
- Targets are explicit tenant records. Without a target, achievement is
  `null`.

## Alerts

`POST /api/v1/production/alerts/evaluate` evaluates:

1. enabled threshold/range/change rules,
2. recent ML findings,
3. stale mapped tags,
4. quality problems,
5. enabled operational rules.

Alerts are deduplicated by tenant, rule/source and tag within a configurable
window. Acknowledging, assigning, resolving, creating a maintenance task and
linking or creating a Copilot investigation are audited. Approval
separation-of-duties is unchanged: production alerts do not approve anything.

## API

| Method | Path | Permission |
| --- | --- | --- |
| `GET` | `/api/v1/production/dashboard` | `production.read` |
| `GET` | `/api/v1/production/machines` | `production.read` |
| `GET` | `/api/v1/production/health` | `production.read` |
| `GET` | `/api/v1/production/trends` | `production.read` |
| `GET` | `/api/v1/production/alerts` | `production.read` |
| `POST` | `/api/v1/production/alerts/evaluate` | `production.manage` |
| `GET/POST` | `/api/v1/production/alerts/rules` | `production.read` / `production.manage` |
| `PATCH/DELETE` | `/api/v1/production/alerts/rules/{id}` | `production.manage` |
| `POST` | `/api/v1/production/alerts/{id}/acknowledge` | `production.manage` |
| `POST` | `/api/v1/production/alerts/{id}/assign` | `production.manage` |
| `POST` | `/api/v1/production/alerts/{id}/resolve` | `production.manage` |
| `POST` | `/api/v1/production/alerts/{id}/maintenance-task` | `production.manage` |
| `POST` | `/api/v1/production/alerts/{id}/link-investigation` | `production.manage` |
| `POST` | `/api/v1/production/alerts/{id}/investigate` | `production.manage` |
| `GET/POST` | `/api/v1/production/targets` | `production.read` / `production.manage` |
| `DELETE` | `/api/v1/production/targets/{id}` | `production.manage` |
| `GET/POST` | `/api/v1/production/downtime` | `production.read` / `production.manage` |
| `GET/POST` | `/api/v1/production/reports` | `production.read` / `production.manage` |
| `GET` | `/api/v1/production/reports/{id}` | `production.read` |

## Reports

Supported report types: `daily_production`, `shift_performance`,
`machine_performance`, `downtime`, `anomaly` and `investigation_summary`.
Reports store the computed payload, data status, limitations and evidence
references. They are advisory; they do not mutate production records.

## Scheduled job

`python -m app.tasks.cli run production-alert-evaluate` evaluates alerts for
every organization with production enabled. Configure the interval with the
deployment scheduler; the job is idempotent per dedupe window.

## Frontend

`/production` renders the production intelligence surface: KPI strip, trend
chart, line performance, machine monitoring with latest readings, industrial
alerts with acknowledge/resolve/maintenance actions, data health, report
generation and target list. It uses the typed client in
`frontend/src/lib/api/production.ts` and shows empty states when the API has no
records. There is no demo data fallback.

## Verification

```bash
cd backend
.venv/bin/python -m pytest tests/test_production.py
.venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/alembic upgrade head

cd ../frontend
npm test
npm run lint
npm run typecheck
npm run build
npx playwright test
```

## Known limitations

- Utilization and OEE depend on complete, reliable downtime records.
- Live historian verification remains the Layer 05 Canary limitation; this
  module does not claim live vendor verification.
- Production reports are internal artifacts. External delivery is not
  implemented.
