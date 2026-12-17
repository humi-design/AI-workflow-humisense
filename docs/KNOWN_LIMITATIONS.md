# Known limitations

Last reviewed: 2026-12-17

## P0 — must resolve before production use

| Limitation | Impact | Next action |
|---|---|---|
| No real Canary historian verification | The adapter is fixture-tested only; a customer's tag model and network may differ | Run tag browse and bounded history against a customer Views endpoint |
| No real cPanel deployment or restore drill | Passenger, cron, TLS, file permissions and backup restore are packaged and locally tested but unverified on the customer host | Execute `docs/LAYER_16_CPANEL_DEPLOYMENT.md` on a real host and record the section 12 results |
| No live third-party provider test | OpenAI, Anthropic and Groq contracts are tested with deterministic fixtures; no production key was used | Run a provider smoke test with a tenant-owned key and record latency and cost |
| Legacy audit rows need re-ingestion | Events written before content verification stored hashes over microsecond timestamps that MySQL truncated | Reseed development data or export and re-ingest historical events |

## P1 — required for the full milestone

| Limitation | Impact | Next action |
|---|---|---|
| Enterprise connectors are not live-verified | Teams, Slack, WhatsApp, ERP, CRM, OPC-UA and MQTT adapters exist and are fixture-tested; no customer tenant was contacted | Validate each adapter against a real sandbox and record results |
| Per-tenant encryption keys | Connector, LLM, SMTP and MFA secrets share an environment-managed key | Add key-version metadata and a rotation runbook |
| Concurrent refresh across tabs | Server rotation is safe; two tabs can still race and revoke a family | Add a grace window or single-refresh-tab coordination without token broadcast |
| WebAuthn browser ceremony untested | Passkey API is tested, but no real authenticator E2E | Add a Playwright virtual authenticator test |
| Audit chain is locally anchored | An operator with direct database access can rewrite the whole chain | Publish periodic chain heads to append-only external storage |
| Workflow step catalogue is small | Agent, tool and approval-gate steps are supported; arbitrary integrations need new step kinds | Add step kinds with explicit contracts and tests |
| ML anomaly models are unlabelled | Isolation Forest anomaly rate is not precision/recall; no labelled industrial validation set was available | Build a verified label set and report precision/recall by machine and failure mode |
| Supervised classifiers are gated | The API correctly returns `not_trained` and no probability, but no classifier is available yet | Wire the verified label pipeline and chronological classifier validation |
| Drift is monitoring only | Drift flags do not retrain or promote models automatically | Add an approval-gated retraining policy after drift is validated on real data |
| ML training is single-worker | `ml-training` is safe for bounded batches but is not a distributed queue | Move large fleets to a dedicated worker or managed job runner |

## P2 — hardening and operations

- `/metrics` is unavailable in production until `METRICS_TOKEN` is set. Set a
  token for the scraper or keep the endpoint on an internal listener.
- No log shipping or alerting integration.
- No automated dependency update bot.
- No synthetic monitoring for connector or scheduled-job health.
- No Redis-backed rate limiting; the MySQL fallback is correct but adds write
  load under attack.
- No separate time-series database; MySQL indexes are sufficient for the
  current bounded workload.
- No load test at projected production concurrency.
- Passenger WSGI cannot carry WebSockets. Humisense has no WebSocket routes today; a future real-time feature needs an ASGI host.
- cPanel cron is not a distributed job queue; large ML training or connector backfills need a dedicated worker.

## Deliberately out of scope

- Autonomous PLC, SCADA or machine control.
- Treating AI-generated hypotheses as confirmed industrial facts.
- Exposing a historian directly to the public internet.
