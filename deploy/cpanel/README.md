# cPanel deployment assets

The canonical procedure is [`docs/LAYER_16_CPANEL_DEPLOYMENT.md`](../../docs/LAYER_16_CPANEL_DEPLOYMENT.md).
The original release checklist remains at [`docs/DEPLOYMENT_CPANEL.md`](../../docs/DEPLOYMENT_CPANEL.md).

| File | Purpose |
| --- | --- |
| `audit_host.py` | Host compatibility audit: Python, Passenger, a2wsgi, MySQL, static root, cron, outbound TLS, SSL, resources, storage, WebSockets. |
| `check_env.py` | Validate production settings and file permissions without printing secrets. |
| `build_frontend.sh` | Build the Vite app with a production API URL and install the SPA `.htaccess`. |
| `deploy_release.sh` | Host-side dependency install, Alembic upgrade, static copy and Passenger restart. |
| `run_task.sh` | Cron wrapper with `flock` and `GET_LOCK` overlap protection, retries and log rotation. |
| `cron.example` | Complete cPanel cron schedule. |
| `site.env.example` | Stable cron path configuration outside the release tree. |
| `backup_database.sh` | `mysqldump` plus document/ML artifact archive with checksums and retention. |
| `restore_database.sh` | Guarded restore requiring `--yes`. |
| `rollback_release.sh` | Restore a previous backend/frontend tree while preserving `.env` and data. |
| `smoke_test.py` | Public and authenticated end-to-end checks, including a create/read/update/delete work-item test. |
| `public_html.htaccess` | SPA fallback, immutable asset caching and basic static hardening. |

All scripts use placeholders such as `/home/USER` and `api.example.com`; replace
them with the real cPanel account and domains.

Run the Python tools with the backend virtualenv so `httpx`, FastAPI and the
application settings are importable:

```bash
cd /home/USER/humisense/backend
.venv/bin/python ../deploy/cpanel/audit_host.py --public-html ../public_html
.venv/bin/python ../deploy/cpanel/check_env.py --env-file .env --public-html ../public_html
.venv/bin/python ../deploy/cpanel/smoke_test.py --base-url https://api.example.com \
  --email operator@example.com
```
