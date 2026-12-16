# Deployment

The reference target is a cPanel host: a static frontend, a Python application
managed by Passenger, MySQL 8 and cron. The same artifacts run on a VPS or a
container host.

## Topology

### Recommended: split subdomains

```
app.example.com   → static frontend (public_html)
api.example.com   → Python application (Passenger, ASGI wrapped with a2wsgi)
MySQL 8           → localhost
```

This avoids path conflicts between static assets and the API, and keeps the
Python application isolated in its own document root.

### Alternative: one domain with a reverse proxy

If the host allows `mod_proxy`, the frontend can live at the domain root and
`/api` can be proxied to the Python process. Confirm with the hosting provider
before relying on it.

## Prerequisites

- cPanel account with "Setup Python App" (Python 3.11 or newer)
- MySQL 8 database and user
- SSH access (strongly recommended) or cPanel Terminal
- Node.js only on the build machine, not on the server

## 1. Build the frontend

On a build machine, from the repository root:

```bash
cd frontend
npm ci
printf 'VITE_API_BASE_URL=https://api.example.com/api/v1\n' > .env.production
npm run build
```

`frontend/dist` now contains immutable assets plus `index.html`.

Upload the **contents** of `frontend/dist` to `public_html` (not the `dist`
folder itself). Then add `public_html/.htaccess` so client-side routes work:

```apache
<IfModule mod_rewrite.c>
  RewriteEngine On
  RewriteBase /
  RewriteRule ^index\.html$ - [L]
  RewriteCond %{REQUEST_FILENAME} !-f
  RewriteCond %{REQUEST_FILENAME} !-d
  RewriteRule . /index.html [L]
</IfModule>
```

Only pre-compressed and static files should be served from here. Never upload
`frontend/.env` or `node_modules`.

If the frontend and API share a domain, exclude `/api` from the rewrite:

```apache
RewriteCond %{REQUEST_URI} !^/api/
```

## 2. Create the database

In cPanel → MySQL Databases:

1. Create a database, for example `humisense`.
2. Create a user with a strong password.
3. Add the user to the database with **ALL PRIVILEGES**.
4. Note the generated prefix, for example `cpaneluser_humisense`.

The resulting URL:

```dotenv
DATABASE_URL=mysql+aiomysql://cpaneluser_humisense:URL_ENCODED_PASSWORD@localhost:3306/cpaneluser_humisense?charset=utf8mb4
```

URL-encode characters such as `@`, `:`, `/`, `#` and `%`. Run
`python -c "import urllib.parse; print(urllib.parse.quote('your-password'))"`
to encode the password.

## 3. Deploy the backend

1. Upload `backend/` to `/home/USER/humisense/backend`, excluding `.venv`,
   `__pycache__`, `.env` and local logs.
2. In cPanel → Setup Python App, create an application:
   - Python version: 3.11 or newer
   - Application root: `humisense/backend`
   - Application URL: `api.example.com`
   - Application startup file: `passenger_wsgi.py`
   - Entry point: `application`
3. Open the generated virtual environment command shown by cPanel, for example:

```bash
source /home/USER/virtualenv/api.example.com/3.11/bin/activate
cd /home/USER/humisense/backend
pip install --upgrade pip
pip install -r requirements.txt
```

4. Create `backend/.env` from `.env.example` and set production values:

```dotenv
ENVIRONMENT=production
DEBUG=false
SECRET_KEY=<48+ random characters>
DATABASE_URL=mysql+aiomysql://...
CORS_ORIGINS=https://app.example.com
CORS_ALLOW_CREDENTIALS=true
ALLOWED_HOSTS=api.example.com
LOG_LEVEL=INFO
LOG_FORMAT=json
DB_REQUIRE_ON_STARTUP=false
ENABLE_DOCS=false
ACCESS_TOKEN_TTL_MINUTES=15
REFRESH_TOKEN_TTL_DAYS=30
COOKIE_SECURE=true
COOKIE_SAMESITE=lax
COOKIE_DOMAIN=
REQUIRE_EMAIL_VERIFICATION=true
MFA_ENABLED=true
STEP_UP_TTL_MINUTES=10
WEBAUTHN_ENABLED=true
WEBAUTHN_RP_ID=app.example.com
WEBAUTHN_RP_NAME=Humisense Brain
WEBAUTHN_ORIGIN=https://app.example.com
EMAIL_TRANSPORT=smtp
EMAIL_FROM_ADDRESS=no-reply@example.com
EMAIL_FROM_NAME=Humisense Brain
SMTP_HOST=mail.example.com
SMTP_PORT=587
SMTP_USERNAME=no-reply@example.com
SMTP_PASSWORD=<smtp password>
SMTP_USE_TLS=true
SMTP_USE_SSL=false
EMAIL_OUTBOX_BATCH_SIZE=50
EMAIL_OUTBOX_MAX_ATTEMPTS=5
EMAIL_DEDUP_WINDOW_MINUTES=5
TRUST_FORWARDED_HEADERS=false
TRUSTED_PROXY_IPS=
```

Generate the secret:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

5. Lock down the environment file:

```bash
chmod 600 /home/USER/humisense/backend/.env
```

6. Apply migrations from the activated environment:

```bash
cd /home/USER/humisense/backend
alembic upgrade head
alembic current
```

7. Restart the application:

```bash
mkdir -p /home/USER/humisense/backend/tmp
touch /home/USER/humisense/backend/tmp/restart.txt
```

The cPanel UI also exposes a Restart button.

## 4. Cron tasks

cPanel → Cron Jobs. Use the absolute virtualenv Python and `cd` into the
backend so `.env` and imports resolve:

```cron
* * * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/api.example.com/3.11/bin/python -m app.tasks.cli run email-outbox >> /home/USER/logs/humisense-tasks.log 2>&1
*/5 * * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/api.example.com/3.11/bin/python -m app.tasks.cli run db-check >> /home/USER/logs/humisense-tasks.log 2>&1
*/10 * * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/api.example.com/3.11/bin/python -m app.tasks.cli run connector-retry >> /home/USER/logs/humisense-tasks.log 2>&1
*/15 * * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/api.example.com/3.11/bin/python -m app.tasks.cli run alert-evaluate >> /home/USER/logs/humisense-tasks.log 2>&1
0 * * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/api.example.com/3.11/bin/python -m app.tasks.cli run provider-health >> /home/USER/logs/humisense-tasks.log 2>&1
*/30 * * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/api.example.com/3.11/bin/python -m app.tasks.cli run ml-anomaly-scan >> /home/USER/logs/humisense-tasks.log 2>&1
* * * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/api.example.com/3.11/bin/python -m app.tasks.cli run ml-training >> /home/USER/logs/humisense-tasks.log 2>&1
15 * * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/api.example.com/3.11/bin/python -m app.tasks.cli run approval-expiry >> /home/USER/logs/humisense-tasks.log 2>&1
30 2 * * * cd /home/USER/humisense/backend && /home/USER/virtualenv/api.example.com/3.11/bin/python -m app.tasks.cli run retention-run >> /home/USER/logs/humisense-tasks.log 2>&1
```

List available tasks:

```bash
cd /home/USER/humisense/backend
python -m app.tasks.cli list
```

Long AI or connector operations belong in cron jobs or explicit async work,
not in a Passenger request. Passenger enforces request timeouts and blocks the
worker while a request is open.

## 5. Verify the deployment

```bash
curl -i https://api.example.com/api/v1/health/live
curl -i https://api.example.com/api/v1/health/ready
curl -s https://api.example.com/api/v1/meta
```

Expected:

- `live` returns `200` with a version and environment.
- `ready` returns `200` and `checks.database.status == "ok"`.
- CORS preflight from the frontend origin succeeds:

```bash
curl -i -X OPTIONS https://api.example.com/api/v1/health \
  -H 'Origin: https://app.example.com' \
  -H 'Access-Control-Request-Method: GET'
```

- The frontend loads and the System status card shows `Operational`.
- The cron log contains a JSON line with `"task": "db-check"`.
- Registration creates a pending row in `email_outbox`; the next
  `email-outbox` cron run marks it `sent` or schedules a retry.
- If SMTP is misconfigured, the row stays `failed` with `attempts` and
  `next_attempt_at`; the API remains available and the failure is visible to
  administrators. Fix SMTP, then run the task again.

## 6. Updates

```bash
# 1. Back up the database first.
# 2. Upload the new backend files.
source /home/USER/virtualenv/api.example.com/3.11/bin/activate
cd /home/USER/humisense/backend
pip install -r requirements.txt
alembic upgrade head
touch tmp/restart.txt

# 3. Rebuild and upload the frontend.
cd frontend && npm ci && npm run build
# upload dist/* to public_html
```

## 7. Platform administrators

Platform-level tenant lifecycle endpoints require `users.is_superuser = 1` in
the database. There is no environment flag, seeded account or token role that
grants this. Promote a real operator explicitly, with a change record:

```sql
UPDATE users SET is_superuser = 1 WHERE email = 'operator@example.com';
```

Every platform action writes an organization lifecycle event and an audit
event. Demote the account when the operation is complete.

## 8. Rollback

```bash
cd /home/USER/humisense/backend
alembic downgrade -1        # only if the migration is reversible
touch tmp/restart.txt
```

Re-upload the previous `frontend/dist`. If a migration is destructive, restore
the database backup instead of downgrading.

## Alternative: VPS with nginx and systemd

```nginx
server {
    listen 443 ssl;
    server_name app.example.com;

    root /var/www/humisense/dist;
    index index.html;

    location / {
        try_files $uri /index.html;
    }

    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }
}
```

```ini
# /etc/systemd/system/humisense-api.service
[Unit]
Description=Humisense Brain API
After=network.target mysql.service

[Service]
User=humisense
WorkingDirectory=/srv/humisense/backend
EnvironmentFile=/srv/humisense/backend/.env
ExecStart=/srv/humisense/backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
```

With one domain, use `/api/v1` as `VITE_API_BASE_URL`; no CORS entry is needed.

### Authentication cookies with split subdomains

`app.example.com` and `api.example.com` are same-site, so the default
`COOKIE_SAMESITE=lax` refresh cookie is sent. The API must still allow
credentialed CORS:

```dotenv
CORS_ORIGINS=https://app.example.com
CORS_ALLOW_CREDENTIALS=true
COOKIE_SECURE=true
COOKIE_DOMAIN=.example.com
```

Set `COOKIE_DOMAIN` to the shared parent domain so the browser sends the
refresh cookie to `api.example.com` and frontend JavaScript can read the
non-HttpOnly CSRF cookie from `app.example.com`. The frontend client sends
`credentials: "include"`. Build it with
`VITE_API_BASE_URL=https://api.example.com/api/v1`. If the frontend and API are
on different registrable domains (for example `app.example.net` and
`api.example.com`), use `COOKIE_SAMESITE=none` **and** `COOKIE_SECURE=true`;
browsers reject `SameSite=None` without `Secure`, and third-party cookie
blocking may still prevent refresh. Prefer subdomains of one parent domain.

The refresh cookie is scoped to `/api/v1/auth`, so it is not sent to data
routes. Access tokens stay in memory in the browser and are sent as bearer
headers.

## Operational notes

- Passenger runs the ASGI app through `a2wsgi`; keep request handlers short.
- Set `DB_POOL_SIZE` conservatively on shared hosting. cPanel accounts often cap
  concurrent MySQL connections. Start with `DB_POOL_SIZE=3` and
  `DB_MAX_OVERFLOW=2`.
- `DB_REQUIRE_ON_STARTUP=false` lets the app boot during a database restart.
  Set it to `true` if the platform should retry the process instead.
- Keep `LOG_FORMAT=json` so hosting log collectors can parse records.
- Files: `644` for files, `755` for directories, `600` for `.env`.
- Never place `.env`, `.git`, `node_modules` or `.venv` inside `public_html`.
- Keep `ML_ARTIFACT_PATH` outside `public_html`, permission-restricted and in the
  backup set with MySQL. A missing or checksum-mismatched artifact fails closed.
- Schedule `ml-training` in cron. Do not run training inside a Passenger
  request; Passenger request timeouts and worker blocking apply.
- Disable `ENABLE_DOCS` in production unless the API is private.
- Set `MAX_REQUEST_BYTES` above `DOCUMENT_MAX_BYTES` and mirror the same limit
  in nginx or the hosting proxy. Chunked bodies are buffered up to that limit.
- Keep `LLM_ALLOW_INSECURE_HTTP=false` and `LLM_ALLOW_PRIVATE_NETWORKS=false`
  on public deployments. The LLM transport validates and pins every provider
  address.
- Set `METRICS_TOKEN` if `/metrics` is reachable from the public internet.
- Use `SMTP_USE_TLS=true` or `SMTP_USE_SSL=true`; production configuration
  rejects plaintext SMTP.

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| 503 from `/health/ready` | Wrong DB URL, missing grants or MySQL down | Check cPanel DB prefix, URL-encoded password and `localhost`; run `alembic current` |
| `cryptography package is required` | MySQL 8 `caching_sha2_password` | Ensure `pymysql[rsa]` installed (`pip install -r requirements.txt`) |
| `No module named app` | Passenger working directory or startup file wrong | Set application root to `backend`, startup file `passenger_wsgi.py` |
| CORS error in browser | Origin missing from `CORS_ORIGINS` | Add the exact scheme + host; restart app |
| `DisallowedHost` | Host missing from `ALLOWED_HOSTS` | Add `api.example.com`; restart app |
| Frontend routes 404 on refresh | Missing SPA rewrite | Add the `.htaccess` block above |
| Cron does nothing | Interactive shell profile not loaded in cron | Use absolute venv Python and `cd` in the cron command |
| `Permission denied` on `tmp/restart.txt` | Wrong ownership | `chmod 755 tmp` and ensure the app user owns it |
