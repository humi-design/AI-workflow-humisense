# Security model

## Status of this release

This release establishes the security foundation and the Layer 02 data
architecture. It deliberately contains:

- **no login endpoints** and **no fake authentication**;
- **no seeded users, passwords or API keys**;
- **no trust in client-supplied tenant, user or role headers**;
- data routes that require a **signed bearer JWT** and reject missing or
  invalid credentials with `401`.

Password hashing, JWT issuance/verification and tenant authorization helpers
exist as primitives. The authentication slice must issue real tokens through a
login flow; it must not bypass the existing `get_principal` dependency.

## Assets

| Asset | Sensitivity |
| --- | --- |
| Organization data | High — cross-tenant disclosure is a critical incident |
| User records and password hashes | High |
| JWT signing secret | Critical |
| Database credentials | Critical |
| LLM provider keys | High — billable and data-bearing |
| Connector credentials | High |
| Logs and request ids | Medium — may contain metadata |

## Implemented controls

### Secrets

- All runtime secrets come from environment variables or `backend/.env`.
- `.env` and `.env.*` are ignored by git; only `.env.example` is tracked.
- `SECRET_KEY` has no default and must be at least 32 characters.
- Secrets use Pydantic `SecretStr`; representations do not expose values.
- `Settings.database_url_safe` masks the database password for logs and errors.
- Provider status reports only whether a key exists, never the key.

### Tenant isolation

- `organizations` is the tenant boundary. Business tables must carry
  `organization_id`.
- Repositories require an explicit `organization_id`; an empty value raises.
- `BaseRepository` filters every read by the tenant column and hides
  soft-deleted rows by default.
- `Principal` requires both `user_id` and `organization_id`.
- Data routes derive the tenant from `get_principal` after JWT verification.
  No data route accepts an organization id from the request body or query.
- `ensure_organization_access()` raises `403` for a cross-tenant resource.
- Headers such as `X-Organization-Id`, `X-Tenant-Id` and `X-Org-Id` are listed
  in `UNTRUSTED_TENANT_HEADERS` and are not read anywhere.
- Services validate every referenced foreign key (employee, task, user,
  machine, connector, document, …) against the caller's organization before a
  write. A guessed cross-tenant id returns `404`.
- Tests cover cross-tenant reads and writes, per-tenant unique constraints,
  soft-delete filtering and `X-Organization-Id` / `X-Tenant-Id` spoofing.

Correct pattern used by every data route:

```python
async def list_work_items(
    principal: PrincipalDep,
    session: DbSessionDep,
) -> list[WorkItemRead]:
    return await WorkItemService(session).list(
        organization_id=principal.organization_id
    )
```

### Authentication and authorization primitives

- Passwords: Argon2id through `pwdlib`, minimum length 10, malformed hashes fail
  closed.
- Tokens: JWT signed with the configured algorithm (HS256 by default).
- Decoding enforces issuer, audience, expiry, issue time, subject and
  organization claims (`org`), and the `typ == "access"` marker.
- Tokens carry `jti` for future revocation and `roles` for coarse authorization.
- `Principal.has_role()` exists; role checks must be explicit per route.
- Role/permission tables exist, but token role claims are authoritative until
  the authentication slice resolves roles from the database. `AdminPrincipalDep`
  requires the `admin` claim; creating global permissions requires the
  `superadmin` claim.

### Input validation

- Every request body, path and query parameter is typed with Pydantic/FastAPI.
- Validation errors return `422` with location, message and type only. Raw input
  is not echoed, because it may contain secrets.
- Settings are validated at import time; invalid production configuration stops
  the process.
- SQL is built with SQLAlchemy expressions; no string concatenation of user
  input is used.

### HTTP hardening

- `TrustedHostMiddleware` with an explicit allow-list.
- CORS allow-list; wildcard origins are rejected in production and cannot be
  combined with credentials.
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: no-referrer`
- `Permissions-Policy` denies camera, microphone and geolocation.
- `Strict-Transport-Security` when running in production behind TLS.
- Request ids are validated against `[A-Za-z0-9._-]{8,64}` before reuse, so
  untrusted input cannot forge log records.

### Error handling

- Expected failures use `AppError` subclasses with stable codes.
- Unknown exceptions return `500` with a generic message; details stay in logs.
- SQLAlchemy errors return `503` without SQL, parameters or driver details.
- `WWW-Authenticate: Bearer` is returned with `401` responses.
- A request id is included in every error body for support correlation.

### Logging

- JSON logs include request id, method, path, status, duration and client IP.
- Passwords, tokens, API keys and database URLs are never logged.
- Authorization headers are not logged.
- Access logging is centralized so duplicate or inconsistent records are
  avoided.

### Database

- MySQL 8 with `utf8mb4`.
- Least privilege is expected: the application user only needs DML/DDL on its
  own schemas.
- Foreign keys use `ON DELETE CASCADE` for tenant ownership and `SET NULL`
  for optional cross-record references. Composite unique constraints prevent
  tenant-local duplicates.
- Soft deletion (`deleted_at`) preserves history for work items, tasks,
  conversations, documents, knowledge records, employees and connectors.
- JSON columns hold only variable payloads; relational fields remain columns.
- `audit_events` is append-only at the API layer (read-only route); services can
  record actor, action, entity, before/after and request id.
- The MySQL session is pinned to `+00:00`, so timestamps are UTC.
- `pool_pre_ping` avoids stale connections after database restarts.

## Forbidden patterns

1. Do not add an authentication dependency that accepts `X-User-Id`,
   `X-Organization-Id`, `X-Roles` or similar headers.
2. Do not seed default users or default passwords.
3. Do not log tokens, password hashes, API keys or full database URLs.
4. Do not disable host or CORS validation to make a deployment work.
5. Do not commit `.env` files or production credentials.
6. Do not return raw exception messages, SQL or stack traces to clients.
7. Do not scope queries by tenant in the route only; enforce it in repositories.

## Production checklist

- [ ] `ENVIRONMENT=production`, `DEBUG=false`
- [ ] `SECRET_KEY` generated with `secrets.token_urlsafe(48)` and stored only on
      the server
- [ ] `DATABASE_URL` uses a dedicated least-privilege MySQL user
- [ ] `CORS_ORIGINS` lists exact frontend origins (no `*`)
- [ ] `ALLOWED_HOSTS` lists the API hostnames (no `*`)
- [ ] `ENABLE_DOCS=false` unless the API is private
- [ ] TLS terminated by the host or reverse proxy
- [ ] `LOG_FORMAT=json` and log retention configured
- [ ] `.env` permissions `600`, outside the web root
- [ ] Cron uses the absolute virtualenv Python
- [ ] Backups tested, including restore
- [ ] Provider keys scoped to the minimum required permissions
- [ ] `alembic current` equals `head` after deployment

## Threat model (STRIDE summary)

| Threat | Current mitigation | Next step |
| --- | --- | --- |
| Spoofing | Signed JWT required on data routes; no header trust | Login, refresh rotation, MFA |
| Tampering | Pydantic validation, parameterized SQL, signed JWT | Tamper-evident audit storage |
| Repudiation | Request ids, structured logs, persisted audit events | Append-only audit retention and export |
| Information disclosure | Error sanitization, tenant-scoped queries and reference checks, secret masking | Per-tenant encryption keys for connector credentials |
| Denial of service | DB pool limits, health timeouts | Rate limiting and request size limits |
| Elevation of privilege | Explicit tenant and role helpers | Central policy layer and tests per route |

## Authentication roadmap

1. `POST /api/v1/auth/login` with Argon2 verification and generic error messages.
2. Short-lived access tokens plus rotating refresh tokens stored hashed.
3. Token revocation by `jti` and per-user session limits.
4. Password reset with single-use, expiring tokens.
5. Rate limiting and lockout for credential endpoints.
6. Optional MFA (TOTP) for administrators.
7. Organization invitation and role management.

Until this slice lands, no route may claim to be authenticated.

## Data protection

- Collect only the fields required for the product.
- Treat connector payloads and model prompts as confidential customer data.
- Define retention per organization before persisting prompts or embeddings.
- Do not send tenant data to an LLM provider without an explicit data-processing
  agreement and a documented retention policy.
- Connector credentials and webhook secrets are encrypted with Fernet at rest
  (`CONNECTOR_ENCRYPTION_KEY`, falling back to `SECRET_KEY`) and are never
  returned by API schemas. Public webhook receivers require an HMAC-SHA256
  signature over the raw body plus a fresh timestamp.
- Prefer per-tenant encryption keys for connector credentials in a future
  release.

## Reporting

Security issues should be reported privately to the Humisense security owner.
Do not open a public issue containing exploit details, credentials or customer
data.
