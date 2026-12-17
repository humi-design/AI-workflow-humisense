# cPanel deployment checklist

The full procedure, compatibility audit, environment reference, troubleshooting
and rollback guide is
[`LAYER_16_CPANEL_DEPLOYMENT.md`](LAYER_16_CPANEL_DEPLOYMENT.md). The generic
deployment reference remains [`DEPLOYMENT.md`](DEPLOYMENT.md).

## Status

**BLOCKED.** No cPanel account, domain or MySQL instance was available in this
environment. The assets below are implemented and locally tested; they have not
been executed against the customer's host. Do not report a production
deployment until every checkbox is complete and section 12 of the Layer 16
guide is filled in.

## Release checklist

- [ ] Run `deploy/cpanel/audit_host.py` on the host and fix every `fail`.
- [ ] Confirm Python 3.11+, Setup Python App, Passenger and `a2wsgi`.
- [ ] Confirm MySQL 8.x and `utf8mb4_0900_ai_ci`.
- [ ] Create a database-scoped MySQL user; no global privileges.
- [ ] Create `~/.my.cnf` with mode 600 for backups.
- [ ] Build frontend with `deploy/cpanel/build_frontend.sh --api-url ...`.
- [ ] Upload `frontend/dist` contents to `public_html`.
- [ ] Install `deploy/cpanel/public_html.htaccess` as `public_html/.htaccess`.
- [ ] Upload backend excluding `.venv`, `.env`, `logs`, `tmp`, `var`.
- [ ] Create the cPanel Python app: root `backend`, startup
      `passenger_wsgi.py`, entry point `application`.
- [ ] Install `requirements.txt` in the cPanel virtualenv.
- [ ] Create `backend/.env` from `.env.example`; `chmod 600`.
- [ ] Set `ENVIRONMENT=production`, `DEBUG=false`, strong `SECRET_KEY`,
      MySQL URL, exact `CORS_ORIGINS`, `ALLOWED_HOSTS`, `COOKIE_SECURE=true`.
- [ ] Set `ENABLE_DOCS=false`, `LOG_FORMAT=json`, `DB_REQUIRE_ON_STARTUP=false`.
- [ ] Set `EMAIL_TRANSPORT=smtp` and real SMTP credentials, or accept that
      verification/reset email is BLOCKED.
- [ ] Set `WEBAUTHN_RP_ID` and `WEBAUTHN_ORIGIN` to the frontend origin.
- [ ] Run `deploy/cpanel/check_env.py --env-file backend/.env`.
- [ ] Run `python -m alembic upgrade head` and `alembic current`.
- [ ] Create `/home/USER/.humisense/site.env` from `site.env.example`;
      `chmod 600`.
- [ ] Install every entry from `deploy/cpanel/cron.example`.
- [ ] Restart Passenger (`touch backend/tmp/restart.txt`).
- [ ] Verify `/api/v1/health/live`, `/api/v1/health/ready`, `/api/v1/meta`.
- [ ] Verify CORS preflight from the exact frontend origin.
- [ ] Run `deploy/cpanel/smoke_test.py` with a real owner account.
- [ ] Register/verify a real organization and sign in.
- [ ] Verify work-item mutation, inbox, Copilot, Workforce and approval flow.
- [ ] Verify one approved LLM provider call.
- [ ] Verify Canary only if the factory network is reachable.
- [ ] Confirm audit events and cross-tenant denial.
- [ ] Run the backup and restore drill.
- [ ] Record the release artifact hash and Alembic head.

## Cron

```cron
* * * * * /home/USER/humisense/deploy/cpanel/run_task.sh email-outbox
* * * * * /home/USER/humisense/deploy/cpanel/run_task.sh canary-live-poll
*/5 * * * * /home/USER/humisense/deploy/cpanel/run_task.sh db-check
*/5 * * * * /home/USER/humisense/deploy/cpanel/run_task.sh connector-retry
*/5 * * * * /home/USER/humisense/deploy/cpanel/run_task.sh canary-sync
*/5 * * * * /home/USER/humisense/deploy/cpanel/run_task.sh production-alert-evaluate
*/15 * * * * /home/USER/humisense/deploy/cpanel/run_task.sh alert-evaluate
*/15 * * * * /home/USER/humisense/deploy/cpanel/run_task.sh inbox-overdue
*/15 * * * * /home/USER/humisense/deploy/cpanel/run_task.sh approval-expiry
5 * * * * /home/USER/humisense/deploy/cpanel/run_task.sh provider-health
*/30 * * * * /home/USER/humisense/deploy/cpanel/run_task.sh ml-anomaly-scan
*/10 * * * * /home/USER/humisense/deploy/cpanel/run_task.sh ml-training
30 2 * * * /home/USER/humisense/deploy/cpanel/run_task.sh retention-run
15 3 * * 0 /home/USER/humisense/deploy/cpanel/run_task.sh sync-permissions
```

`run_task.sh` uses `flock` when available and the runner uses MySQL `GET_LOCK`;
overlapping runs exit without duplicating work. Logs are written to
`backend/logs/tasks-<task>.log` and rotated at 10 MB.

## Verification status

**BLOCKED.** The local dry run passed the audit, environment, migration,
authenticated smoke, cron entrypoint and WSGI adapter checks. cPanel-specific
checks remain unverified.
