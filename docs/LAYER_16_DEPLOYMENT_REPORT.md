# Layer 16 final deployment report

Date: 2026-12-17
Target: cPanel production hosting
Result: **BLOCKED — no cPanel account or domain was available**

## Executive status

The cPanel deployment package is complete and has been exercised locally. A
real production deployment was **not** performed. The repository does not claim
that Humisense is live on cPanel.

## Modules prepared

| Module | Status | Evidence |
| --- | --- | --- |
| Host compatibility audit | Ready | `deploy/cpanel/audit_host.py` |
| Production environment validator | Ready | `deploy/cpanel/check_env.py` |
| Frontend production build | Ready | `deploy/cpanel/build_frontend.sh`, `public_html.htaccess` |
| Passenger ASGI entrypoint | Ready | `passenger_wsgi.py`, `app/cpanel.py`, unit test |
| Database migrations | Ready | Alembic head `305df85840d1`, local MySQL 8.4 upgrade passed |
| Cron runner | Ready | `run_task.sh`, `cron.example`, MySQL `GET_LOCK` + retry test |
| Backup and restore | Ready | `backup_database.sh`, `restore_database.sh` |
| Rollback | Ready | `rollback_release.sh`, documented DB rollback |
| Smoke tests | Ready | `smoke_test.py`; local authenticated run 15 pass, 2 skipped |
| Deployment documentation | Ready | `docs/LAYER_16_CPANEL_DEPLOYMENT.md` |

## Modules verified locally

- API liveness, readiness and metadata.
- Login, identity and organization list.
- Dashboard/Mini summary, Unified Inbox, Copilot context, AI Workforce
  overview/tools, approval read path and LLM provider configuration.
- Work-item create, read, update and delete persistence.
- `db-check` cron entrypoint.
- Log file access.
- `passenger_wsgi.application` served `/api/v1/health/live` with `200 OK`,
  including FastAPI lifespan startup and shutdown.
- MySQL cross-process task lock and retry recording.
- Backend suite: 222 passed; frontend suite: 53 passed; Playwright: 7 passed.

## Not verified

| Item | Status | Why |
| --- | --- | --- |
| cPanel Python application creation | BLOCKED | No cPanel account |
| Passenger runtime on cPanel | BLOCKED | No host |
| cPanel MySQL grants and charset | BLOCKED | No host |
| AutoSSL/TLS | BLOCKED | No domain |
| cPanel cron execution | BLOCKED | No host |
| Real organization switching | BLOCKED | Local demo has one organization |
| Real OpenAI/Anthropic/Groq/Gemini call | BLOCKED | No customer keys / cost approval |
| Real Canary historian | BLOCKED | No factory network access |
| cPanel backup/restore drill | BLOCKED | No host |
| SMTP delivery | BLOCKED | No production SMTP credentials |

## Unsupported hosting capabilities

- WebSockets over Passenger WSGI. The application currently declares no
  WebSocket routes.
- Long-running background workers. All background work must be cron-batched.
- Horizontal scaling. Shared cPanel is a single application target.
- MariaDB is not covered by the verified MySQL 8 test target.

## Required infrastructure changes

1. Create the cPanel Python application with Python 3.11+, application root
   `backend`, startup file `passenger_wsgi.py`.
2. Create a database-scoped MySQL 8 user and database.
3. Enable AutoSSL for frontend and API hostnames.
4. Install the Layer 16 cron entries with a stable
   `/home/USER/.humisense/site.env`.
5. Allow outbound 443 to approved LLM and Canary hosts.
6. Provide real SMTP and provider credentials.
7. Run the full checklist and record the result.

## Security issues to close before go-live

- Verify no backend source, `.env`, `node_modules` or test artifacts exist under
  `public_html`.
- Verify the MySQL user has no global privileges.
- Verify HTTPS, secure cookies, exact CORS and allowed hosts.
- Verify backups leave the host and are encrypted.
- Verify `/metrics` is token-protected or intentionally 404.
- Remove unused provider API keys.

## Remaining limitations

- Actual cPanel deployment remains BLOCKED.
- Actual restore drill remains BLOCKED.
- Live Canary verification remains BLOCKED.
- Live provider calls require customer keys and explicit cost approval.
- cPanel/Passenger is not suitable for WebSockets or a distributed job queue.

## Definition of done

Layer 16 is **not complete against the definition of done**. The definition
requires deployment and verification in the target production environment.
The package is ready for that execution; the host access is the blocker.
