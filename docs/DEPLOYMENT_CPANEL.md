# cPanel deployment checklist

The canonical deployment procedure is [`DEPLOYMENT.md`](DEPLOYMENT.md). This
page is the release checklist and records what remains unverified.

## Release checklist

- [ ] Build frontend with `VITE_API_BASE_URL=https://api.example.com/api/v1`.
- [ ] Upload `frontend/dist` contents to `public_html`; add SPA `.htaccess`.
- [ ] Upload backend excluding `.venv`, `.env`, `__pycache__`, logs.
- [ ] Create the cPanel Python app with `passenger_wsgi.py` entry point.
- [ ] Install `requirements.txt` in the cPanel virtualenv.
- [ ] Create `backend/.env` from `.env.example`; `chmod 600`.
- [ ] Set `ENVIRONMENT=production`, `DEBUG=false`, strong `SECRET_KEY`,
      MySQL URL, exact `CORS_ORIGINS`, `ALLOWED_HOSTS`, `COOKIE_SECURE=true`.
- [ ] Set `EMAIL_TRANSPORT=smtp` and real SMTP credentials, or accept that
      verification/reset email is BLOCKED.
- [ ] Set `WEBAUTHN_RP_ID` and `WEBAUTHN_ORIGIN` to the real frontend origin.
- [ ] Run `alembic upgrade head` and `alembic current`.
- [ ] Add cron jobs for `email-outbox`, `db-check` and `connector-retry`.
- [ ] Restart Passenger (`tmp/restart.txt`).
- [ ] Verify `/api/v1/health/live`, `/api/v1/health/ready`, `/api/v1/meta`.
- [ ] Verify CORS preflight from the exact frontend origin.
- [ ] Register a real organization, verify email, sign in, create a work item.
- [ ] Confirm the audit event exists and a second tenant cannot read the item.
- [ ] Run the backup and restore drill in
      [`BACKUP_AND_RECOVERY.md`](BACKUP_AND_RECOVERY.md).
- [ ] Record the release artifact hash and migration head.

## Environment values that must not be defaulted

`SECRET_KEY`, `DATABASE_URL`, SMTP credentials, `WEBAUTHN_RP_ID`,
`WEBAUTHN_ORIGIN`, `CORS_ORIGINS` and `ALLOWED_HOSTS`. Production rejects
debug mode, wildcard CORS and wildcard hosts.

## Cron commands

```cron
* * * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/api.example.com/3.11/bin/python -m app.tasks.cli run email-outbox >> /home/USER/logs/humisense-tasks.log 2>&1
*/5 * * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/api.example.com/3.11/bin/python -m app.tasks.cli run db-check >> /home/USER/logs/humisense-tasks.log 2>&1
*/10 * * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/api.example.com/3.11/bin/python -m app.tasks.cli run connector-retry >> /home/USER/logs/humisense-tasks.log 2>&1
```

## Verification status

**BLOCKED.** No cPanel account, domain or MySQL instance is available in this
environment. The steps above have not been executed against a real host and
must not be reported as a verified deployment.
