# Known limitations

Last reviewed: 2026-12-07

## P0 — must resolve before production use

| Limitation | Impact | Next action |
|---|---|---|
| No real Canary historian verification | The adapter is fixture-tested only; a customer's tag model and network may differ | Run tag browse and bounded history against a customer Views endpoint |
| No real cPanel deployment or restore drill | Passenger, cron, TLS, file permissions and backup restore are documented but unverified | Execute `docs/DEPLOYMENT_CPANEL.md` on a real host and record results |
| Connector management UI is incomplete | Tenants cannot create, test, sync or review quarantine from the UI | Build the connector catalogue and operations screens |
| Documents and knowledge have no UI | Backend models/routes exist but users cannot upload or search | Build upload, versions, permissions and search |

## P1 — required for the full milestone

| Limitation | Impact | Next action |
|---|---|---|
| Enterprise connectors are prepared only | Teams, Slack, WhatsApp, ERP, CRM, OPC-UA and MQTT return `501`; REST polling is operational with SSRF controls | Implement adapters one at a time with real contracts and tests |
| Department and employee UI is missing | Backend supports the data; administrators cannot manage it in the console | Add settings screens |
| Task board and comments are incomplete | Inbox shows work items; task assignment/history/comments lack a UI | Add task list/detail and comment API |
| Approval expiration is not implemented | Stale approvals remain pending indefinitely | Add `expires_at`, expiry job and UI state |
| Audit export and tamper evidence | Audit rows are database-backed but not externally verifiable | Add signed export and retention policy |
| Per-tenant encryption keys | Connector/SMTP/MFA secrets share an environment-managed key | Add key-version metadata and rotation runbook |
| Concurrent refresh across tabs | Server rotation is safe; two tabs can still race and revoke a family | Add a grace window or single-refresh-tab coordination without token broadcast |
| WebAuthn browser ceremony untested | Passkey API is tested, but no real authenticator E2E | Add Playwright virtual authenticator test |

## P2 — hardening and operations

- Frontend ESLint is not configured; TypeScript typecheck is the static gate.
- No log shipping or alerting integration.
- No automated dependency update bot.
- No synthetic monitoring for connector/job health.
- No Redis-backed rate limiting; the MySQL fallback is correct but adds write
  load under attack.
- No separate time-series database; MySQL indexes are sufficient for the
  current bounded workload.

## Deliberately out of scope

- Autonomous PLC, SCADA or machine control.
- Treating AI-generated hypotheses as confirmed industrial facts.
- Exposing a historian directly to the public internet.
