# Layer 16 — Humisense cPanel production deployment

Last updated: 2026-12-17

## Deployment status

**NOT DEPLOYED TO CPANEL.** No cPanel account, domain, MySQL instance or SSH
endpoint was available in this environment. The deployment assets, migration
procedure, cron runner, security checks, smoke tests and documentation are
implemented and verified locally. They have not been executed against the
customer's hosting account, so this document does **not** claim a successful
production deployment.

The actual release must be completed by running the checklist in section 5 on
the target cPanel account and recording the results in section 12.

## 1. Hosting compatibility audit

cPanel providers differ. Run the audit on the target host with the application
virtualenv:

```bash
cd /home/USER/humisense
/home/USER/virtualenv/api.example.com/3.11/bin/python \
  deploy/cpanel/audit_host.py \
  --domain api.example.com \
  --frontend-url https://app.example.com \
  --public-html /home/USER/public_html \
  --log-file /home/USER/humisense/backend/logs/tasks-db-check.log \
  --json-out /home/USER/humisense-host-audit.json
```

| Capability | How the audit proves it | Required result |
| --- | --- | --- |
| Python versions | `sys.version`, cPanel EA Python paths | 3.11 or newer selected for the app |
| Python application support | `passenger_wsgi.py`, `PASSENGER_*` environment, cPanel version file | Setup Python App available |
| Passenger configuration | startup file, application root, `tmp/restart.txt` | Application root `backend`, startup `passenger_wsgi.py`, entry point `application` |
| FastAPI ASGI compatibility | `a2wsgi` import and `LifespanASGIMiddleware` wrapping | Adapter installed and lifespan runs |
| MySQL version | `SELECT VERSION()` and `@@version_comment` | MySQL 8.x; MariaDB is not covered by verified testing |
| Database permissions | `SHOW GRANTS` and required privileges | Scoped user with DML, DDL and `REFERENCES` on its own database |
| Static file hosting | `frontend/dist`, `public_html`, `.htaccess` | SPA fallback and immutable asset caching work |
| Cron availability | `crontab -l`, `flock`, `mysqldump`, `mysql` | Cron entries installed; backup tools available |
| Outbound internet | DNS and TLS 443 to OpenAI, Anthropic, Groq, Gemini, optional Canary | Provider and historian hosts reachable |
| Background worker restrictions | cron-only audit | No long-running worker required; all background work is cron |
| WebSocket support | application route inspection | Humisense declares no WebSocket routes; Passenger WSGI is sufficient |
| Memory and CPU | cgroup/physical memory, CPU count, disk free | At least 2 GiB and 2 GiB free recommended |
| File storage limits | `DOCUMENT_STORAGE_PATH`, `ML_ARTIFACT_PATH`, disk usage | Writable, outside `public_html`, with backup capacity |
| SSL support | TLS certificate and expiry | AutoSSL certificate valid for both hostnames |

If any audit check fails, stop. Do not upload a release until the host supports
the required Python application, MySQL and cron capabilities.

### ASGI / Passenger decision

FastAPI is ASGI. cPanel's common Python application runner is Passenger, which
is WSGI. The repository therefore uses:

```text
Passenger -> passenger_wsgi.py -> LifespanASGIMiddleware -> a2wsgi -> FastAPI
```

`app/cpanel.py` runs the FastAPI lifespan startup once before the first request
and requests shutdown at process exit. This keeps the SQLAlchemy pool on the
same event loop that serves requests. WebSockets are not carried over WSGI.
Humisense has no WebSocket routes today. If a future feature needs WebSockets,
long-lived workers, streaming responses or a real job queue, deploy the API on
an ASGI host (VPS/container) and keep only the frontend on cPanel.

## 2. Supported topology

Recommended split subdomains:

```text
app.example.com   -> static frontend in public_html
api.example.com   -> Passenger Python application
MySQL 8           -> localhost, database-scoped cPanel user
cron              -> /home/USER/humisense/deploy/cpanel/run_task.sh
```

A single domain with `/api` proxied to Passenger is possible only when the host
enables `mod_proxy`. Confirm it with the provider. The static `.htaccess`
already excludes `/api` and `/webhooks` from the SPA fallback.

## 3. Prerequisites

- cPanel account with Setup Python App (Python 3.11+).
- MySQL 8 database and a database-scoped user.
- SSH or cPanel Terminal.
- AutoSSL or another valid TLS certificate for both hostnames.
- Node.js only on the build machine, not on the server.
- Outbound TCP 443 to the configured LLM and historian providers.
- A real owner account for authenticated smoke tests.

## 4. Release artifacts

Build the frontend on a build machine:

```bash
cd /path/to/AI-workflow-humisense
deploy/cpanel/build_frontend.sh --api-url https://api.example.com/api/v1
```

This writes `frontend/dist` and installs `dist/.htaccess`. Upload the
**contents** of `frontend/dist` to `public_html`; do not upload the `dist`
directory itself.

Upload the backend excluding `.venv`, `.env`, `__pycache__`, `logs`, `tmp` and
`var` unless preserving existing data.

## 5. Step-by-step deployment

### 5.1 Run the host audit

Run `deploy/cpanel/audit_host.py` as shown in section 1. Fix every `fail`.
Warnings need a written decision in the deployment report.

### 5.2 Create the production database

In cPanel → MySQL Databases:

1. Create a database, for example `cpaneluser_humisense`.
2. Create a dedicated user with a long random password.
3. Grant only that database. Do not use the cPanel account's global MySQL user.
4. Confirm the database charset is `utf8mb4` and collation
   `utf8mb4_0900_ai_ci`.

The URL must use the async driver:

```dotenv
DATABASE_URL=mysql+aiomysql://cpaneluser_humisense:URL_ENCODED_PASSWORD@localhost:3306/cpaneluser_humisense?charset=utf8mb4
```

URL-encode `@`, `:`, `/`, `#` and `%` in the password. Never reuse the local
development password.

Create `~/.my.cnf` for backups with mode `600`:

```ini
[client]
host=localhost
user=cpaneluser_humisense
password=REPLACE_ME
database=cpaneluser_humisense
```

### 5.3 Create the cPanel Python application

In cPanel → Setup Python App:

- Python version: 3.11 or newer.
- Application root: `humisense/backend`.
- Application URL: `api.example.com`.
- Application startup file: `passenger_wsgi.py`.
- Entry point: `application`.

Use the virtualenv command shown by cPanel:

```bash
source /home/USER/virtualenv/api.example.com/3.11/bin/activate
cd /home/USER/humisense/backend
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

`requirements.txt` includes `a2wsgi`, `aiomysql`, `pymysql[rsa]`,
`sqlalchemy[asyncio]`, the ML stack and connector clients. If the host cannot
install the ML stack, remove `numpy`, `pandas` and `scikit-learn` only after
confirming ML features are disabled and accepted as unavailable.

### 5.4 Create the production environment

```bash
cd /home/USER/humisense/backend
cp .env.example .env
chmod 600 .env
```

Set the values in section 6. Generate the secret with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Validate without printing secrets:

```bash
python deploy/cpanel/check_env.py --env-file .env --public-html /home/USER/public_html
```

### 5.5 Apply migrations

```bash
cd /home/USER/humisense/backend
python -m alembic upgrade head
python -m alembic current
```

The current head after Layers 09–15 is `305df85840d1`. A fresh database runs all
migrations. Back up before every later release.

### 5.6 Upload and enable the frontend

```bash
# On the build machine
deploy/cpanel/build_frontend.sh --api-url https://api.example.com/api/v1

# On the host, after uploading dist contents
cp deploy/cpanel/public_html.htaccess /home/USER/public_html/.htaccess
```

The `.htaccess` provides SPA fallback, immutable hashed-asset caching,
`index.html` no-store, basic security headers and denial of `.env`, `.py`,
`.map` and `.git` paths.

### 5.7 Restart Passenger

```bash
mkdir -p /home/USER/humisense/backend/tmp
touch /home/USER/humisense/backend/tmp/restart.txt
```

The cPanel UI also has a Restart button.

### 5.8 Install cron

Create the stable site file outside the release tree:

```bash
mkdir -p /home/USER/.humisense
cp /home/USER/humisense/deploy/cpanel/site.env.example /home/USER/.humisense/site.env
chmod 600 /home/USER/.humisense/site.env
```

Edit `HUMISENSE_APP_ROOT`, `HUMISENSE_PYTHON` and log paths. Then install the
entries from `deploy/cpanel/cron.example` in cPanel → Cron Jobs. `run_task.sh`
uses `flock` when available; the task runner also uses MySQL `GET_LOCK`, so a
second invocation exits instead of duplicating work.

### 5.9 TLS, CORS and cookies

- Enable AutoSSL for `app.example.com` and `api.example.com`.
- Set `CORS_ORIGINS=https://app.example.com`.
- Set `ALLOWED_HOSTS=api.example.com`.
- Set `COOKIE_SECURE=true` and `COOKIE_SAMESITE=lax`.
- Set `WEBAUTHN_RP_ID=app.example.com` and
  `WEBAUTHN_ORIGIN=https://app.example.com`.
- Set `TRUST_FORWARDED_HEADERS=true` only when `TRUSTED_PROXY_IPS` lists the
  cPanel/Apache proxy addresses.

### 5.10 Run the smoke tests

```bash
cd /home/USER/humisense/backend
python ../deploy/cpanel/smoke_test.py \
  --base-url https://api.example.com \
  --frontend-url https://app.example.com \
  --email owner@example.com \
  --password 'REPLACE_ME' \
  --organization-slug example \
  --run-cron \
  --backend-root /home/USER/humisense/backend \
  --log-file /home/USER/humisense/backend/logs/tasks-db-check.log
```

The script covers liveness, readiness, metadata, login, identity, organization
list, organization switch when an ID is supplied, dashboard summary, inbox,
Copilot context, workforce overview/tools, approvals, provider configuration,
work-item create/read/update/delete, cron entrypoint and log access. Pass
`--llm` only when a billable provider call is approved. Pass `--skip-mutations`
for a read-only run.

## 6. Environment variable reference

Secrets are never printed by the deployment scripts.

| Variable | Production value |
| --- | --- |
| `ENVIRONMENT` | `production` |
| `DEBUG` | `false` |
| `SECRET_KEY` | 48+ random characters; never the template value |
| `DATABASE_URL` | `mysql+aiomysql://...@localhost:3306/cpaneluser_humisense?charset=utf8mb4` |
| `CORS_ORIGINS` | Exact frontend origin, no wildcard |
| `CORS_ALLOW_CREDENTIALS` | `true` when using refresh cookies |
| `ALLOWED_HOSTS` | Exact API hostname |
| `ENABLE_DOCS` | `false` |
| `LOG_LEVEL` | `INFO` |
| `LOG_FORMAT` | `json` |
| `COOKIE_SECURE` | `true` |
| `COOKIE_SAMESITE` | `lax` (use `none` only with a cross-site frontend and secure cookies) |
| `COOKIE_DOMAIN` | Empty for host-only cookies, or the exact shared parent domain |
| `REQUIRE_EMAIL_VERIFICATION` | `true` when SMTP is configured |
| `MFA_ENABLED` | `true` |
| `WEBAUTHN_ENABLED` | `true` |
| `WEBAUTHN_RP_ID` | Frontend hostname, no scheme |
| `WEBAUTHN_ORIGIN` | `https://app.example.com` |
| `EMAIL_TRANSPORT` | `smtp` |
| `EMAIL_FROM_ADDRESS` | Real sender address |
| `SMTP_HOST` / `SMTP_PORT` | Provider SMTP endpoint |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | SMTP credentials |
| `SMTP_USE_TLS` / `SMTP_USE_SSL` | Exactly one enabled |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | Small values on shared hosting, for example 5/5 |
| `DB_REQUIRE_ON_STARTUP` | `false` so a transient DB restart does not take down Passenger |
| `MAX_REQUEST_BYTES` | At least `DOCUMENT_MAX_BYTES`; default 32 MB |
| `DOCUMENT_STORAGE_PATH` | Outside `public_html` |
| `ML_ARTIFACT_PATH` | Outside `public_html` |
| `CONNECTOR_ALLOW_PRIVATE_NETWORKS` | `false` on a public host |
| `CONNECTOR_ALLOW_INSECURE_HTTP` | `false` |
| `LLM_ALLOW_INSECURE_HTTP` | `false` |
| `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GROQ_API_KEY` / `GEMINI_API_KEY` | Only the providers in use |
| `METRICS_TOKEN` | Set if `/metrics` must be reachable; otherwise it returns 404 in production |
| `TRUST_FORWARDED_HEADERS` | `true` only with `TRUSTED_PROXY_IPS` |

## 7. Scheduled jobs

| Task | Schedule | Purpose | Idempotency / overlap |
| --- | --- | --- | --- |
| `email-outbox` | every minute | Deliver transactional email | Claims due rows and records attempts |
| `canary-live-poll` | every minute | Poll live historian contexts | Per-connection lock and checkpoints |
| `db-check` | every 5 minutes | Prove database connectivity | Read-only |
| `connector-retry` | every 5 minutes | Replay failed deliveries | Due-time and attempt counters |
| `canary-sync` | every 5 minutes | Historical Canary sync | Per-connection sync lock |
| `production-alert-evaluate` | every 5 minutes | Industrial alert rules | Alert dedupe windows |
| `alert-evaluate` | every 15 minutes | Operational alerts | Dedupe keys |
| `inbox-overdue` | every 15 minutes | Notify overdue work | Daily dedupe key per item |
| `approval-expiry` | every 15 minutes | Expire stale approvals | Status transition is idempotent |
| `provider-health` | hourly | Test configured LLM providers | Updates health state |
| `ml-anomaly-scan` | every 30 minutes | Score recent readings | Per-model/tag cooldown and duplicate check |
| `ml-training` | every 10 minutes | Run queued training | Queued jobs and bounded batches |
| `retention-run` | daily 02:30 UTC | Apply retention policies | Batched, policy-scoped |
| `sync-permissions` | weekly Sunday 03:15 UTC | Refresh default roles | Upserts roles/permissions |

Every task writes a `task_runs` row with status, attempt count and error. The
runner retries transient failures twice by default with exponential backoff.
Cron output goes to `backend/logs/tasks-<task>.log`, rotated at 10 MB.

## 8. Production security controls

- HTTPS only; AutoSSL certificates for frontend and API.
- `COOKIE_SECURE=true`; refresh tokens remain HttpOnly; CSRF double-submit on
  refresh/logout.
- Exact CORS origins and allowed hosts; wildcards rejected in production.
- Database user scoped to one database; no global privileges.
- `.env` mode `600`; secrets never copied into `public_html`.
- `ENABLE_DOCS=false`; API schema is not public.
- SSRF-safe outbound transport; private networks denied by default.
- LLM and connector credentials encrypted at rest with the application key.
- Logs redact URL credentials, bearer tokens and provider keys.
- Audit events for authentication, approvals, AI completions, connector tests
  and document downloads.
- `/metrics` returns 404 in production unless `METRICS_TOKEN` is set.
- Backups contain the database and application files; checksum and copy
  off-host.

## 9. Backup and recovery

Backup:

```bash
cd /home/USER/humisense
HUMISENSE_DB_NAME=cpaneluser_humisense \
  deploy/cpanel/backup_database.sh \
  --db-name cpaneluser_humisense \
  --backup-dir /home/USER/backups/humisense
```

Restore:

```bash
deploy/cpanel/restore_database.sh \
  --db-name cpaneluser_humisense \
  --dump /home/USER/backups/humisense/humisense-db-YYYYMMDDTHHMMSSZ.sql.gz \
  --yes
```

Then restart Passenger, run `alembic current`, and run the smoke tests. Keep at
least one encrypted copy off the cPanel host. Test a restore into a separate
database before relying on the procedure.

## 10. Rollback

1. Stop new writes or put the application in maintenance mode.
2. Snapshot the current backend and database.
3. Restore the previous backend/frontend tree:

```bash
deploy/cpanel/rollback_release.sh \
  --app-root /home/USER/humisense/backend \
  --previous-backend /home/USER/releases/previous/backend \
  --public-html /home/USER/public_html \
  --previous-frontend /home/USER/releases/previous/frontend
```

4. If the release changed the schema, restore the matching database dump. Do not
   run `alembic downgrade` blindly; confirm the migration's downgrade is safe.
5. Restart Passenger and rerun health and smoke checks.

## 11. Troubleshooting

| Symptom | Likely cause | Check |
| --- | --- | --- |
| `503` from `/health/ready` | Wrong DB URL, grant or MySQL down | `check_env.py`, `alembic current`, MySQL error log |
| `No module named app` | Passenger application root/startup file wrong | Set root to `backend`, startup `passenger_wsgi.py` |
| `500` on first request | ASGI lifespan or settings failure | `backend/logs`, `passenger_wsgi.py`, `check_env.py` |
| `413` on upload | `MAX_REQUEST_BYTES` or `DOCUMENT_MAX_BYTES` too low | Raise both within host limits |
| CORS error | Origin not exact or credentials misconfigured | `CORS_ORIGINS`, `CORS_ALLOW_CREDENTIALS` |
| Login cookie not stored | `COOKIE_SECURE`/domain/samesite mismatch | Browser devtools, `COOKIE_*` values |
| Cron does nothing | `site.env` paths wrong or Python not executable | Run `run_task.sh db-check` manually |
| Cron duplicate runs | `flock` unavailable and DB lock not reached | Check task logs for `task_skipped_locked` |
| LLM calls fail | Outbound 443 blocked, key wrong, URL insecure | `audit_host.py`, provider test endpoint |
| Canary fails | Factory network not reachable from host | Confirm approved VPN/tunnel; never expose historian publicly |
| Static route 404 | SPA `.htaccess` missing or `/api` rewrite conflict | `public_html/.htaccess` |
| Assets stale | Cache header/version mismatch | Hashed asset names and immutable cache policy |

## 12. Verification record

Complete this table on the real host. Until then, the cPanel rows are
**BLOCKED**, not passed.

| Check | Local result | cPanel result |
| --- | --- | --- |
| Host audit | Script executed against local Linux; correctly reported “not cPanel” | BLOCKED |
| Backend tests | 222 passed (expected after Layer 16 tests) | BLOCKED |
| Frontend tests | 53 passed | BLOCKED |
| Playwright | 7 passed | BLOCKED |
| Ruff | Passed | BLOCKED |
| Frontend build | Passed | BLOCKED |
| Alembic upgrade | Local MySQL 8.4 passed | BLOCKED |
| Passenger/WSGI adapter | Unit test and direct `passenger_wsgi.application` 200 on `/health/live` | BLOCKED |
| Cron task lock and retry | Unit test passed | BLOCKED |
| Local authenticated smoke | 15 pass, 2 skipped (no second org, no billable LLM call) | BLOCKED |
| Real cPanel login | Not run | BLOCKED |
| Real organization switch | Not run | BLOCKED |
| Real LLM provider call | Not run | BLOCKED |
| Real Canary connectivity | Not run | BLOCKED |
| Backup/restore drill | Not run on cPanel | BLOCKED |

## 13. Final deployment report

### Successfully prepared and locally verified

- cPanel host audit, production environment validator, frontend build script,
  release deploy script, cron wrapper, backup/restore scripts, rollback script
  and smoke test.
- Passenger ASGI adapter with lifespan startup/shutdown.
- MySQL `GET_LOCK` task overlap protection and retry/attempt recording.
- Full cron schedule for connectors, ingestion, quality, reports, ML and
  retention.
- SPA `.htaccess` with fallback, cache policy and secret-file denial.
- Local MySQL 8 migration and authenticated smoke test.

### Not deployed / failed

- No actual cPanel account was available. Frontend and backend were not
  uploaded to a cPanel host.
- cPanel Passenger startup, AutoSSL, cron execution, MySQL grants and real
  provider connectivity were not verified.
- No backup/restore drill was run on cPanel.

### Unsupported or constrained hosting capabilities

- Passenger WSGI does not support WebSockets. Humisense currently has no
  WebSocket routes.
- cPanel cron is not a job queue. Long ML training, large connector backfills
  and high-volume ingestion need a dedicated worker or managed queue.
- Shared hosting may cap MySQL connections, memory and CPU. Keep `DB_POOL_SIZE`,
  ML batches and connector limits conservative.
- MariaDB is not covered by the verified test target. Use MySQL 8.

### Required infrastructure changes

- Create the cPanel Python application, database-scoped MySQL user, AutoSSL
  certificates, cron entries and stable `site.env`.
- Allow outbound 443 to the configured LLM and Canary hosts.
- If WebSockets, streaming or long-running workers become required, move the
  API to an ASGI host.

### Security issues to close before go-live

- Confirm no backend source or `.env` exists under `public_html`.
- Confirm the database user has no global privileges.
- Confirm HTTPS redirect and HSTS policy with the host.
- Confirm backup copies leave the cPanel host and are encrypted.
- Confirm real SMTP and provider keys, then remove unused provider keys.
- Confirm `/metrics` is token-protected or intentionally returns 404.

### Remaining limitations

- Actual cPanel deployment and restore drill remain BLOCKED.
- Real Canary historian verification remains BLOCKED.
- Live OpenAI/Anthropic/Groq/Gemini calls require customer keys and cost
  approval.
- cPanel hosting is not suitable for horizontal scale or WebSocket workloads.
