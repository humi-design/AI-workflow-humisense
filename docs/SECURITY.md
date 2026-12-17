# Security model

## Status of this release

This release establishes the security foundation, the Layer 02 data
architecture, the connector platform, Layer 05A authentication and the Layer 05B
tenant-security hardening. It contains:

- registration, login, logout, refresh rotation, revocation, password reset,
  email verification, invitations and organization switching;
- optional TOTP MFA with hashed one-time recovery codes and an organization
  enforcement policy;
- WebAuthn passkeys for passwordless sign-in and strong authentication;
- short-lived step-up re-authentication for sensitive tenant and platform
  actions;
- database-backed rate limits, account lockout with capped exponential backoff
  and security-event deduplication;
- a durable email outbox for verification, reset, invitation and security mail,
  with optional per-tenant SMTP and encrypted credentials;
- platform-operator tenant lifecycle controls gated by `users.is_superuser`;
- **no fake authentication** and **no seeded users, passwords or API keys**;
- **no trust in client-supplied tenant, user or role headers**;
- data routes that require a **signed bearer JWT bound to a server-side
  session**, and reject missing, revoked, expired or cross-tenant credentials.

Every protected request passes through `get_principal`, which re-checks the
session, user, organization and active membership against the database.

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
- Tests cover cross-tenant reads and writes, global user identity, soft-delete
  filtering and `X-Organization-Id` / `X-Tenant-Id` spoofing.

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

### Authentication and authorization

- Passwords: Argon2id through `pwdlib`, minimum length 10, malformed hashes fail
  closed. Password hashes are never returned by an API.
- Access tokens: JWT signed with the configured algorithm (HS256 by default),
  15-minute default TTL. Decoding enforces issuer, audience, expiry, issue time,
  subject, organization claim (`org`), session id (`sid`), `jti` and the
  `typ == "access"` marker.
- Every request loads the `AuthSession` by `sid` and rejects it unless it is
  active, unexpired, belongs to the same user and organization, and has not
  been replaced. The `jti` is also checked against `revoked_access_tokens`.
- Refresh tokens are random 256-bit values. Only their SHA-256 hash is stored.
  Refresh rotates the token: the old session is marked replaced and a new
  session is created in the same family. Replaying an old token revokes the
  entire family.
- Refresh and logout require a double-submit CSRF check: the non-HttpOnly
  `humisense_csrf` cookie must equal the `X-CSRF-Token` header.
- Logout revokes the access token `jti` and the session; `logout-all` revokes
  every active session for the user. Password reset also revokes all sessions.
  A user can list sessions and revoke an individual session; revoking the
  current session clears the refresh and CSRF cookies.
- Users are globally unique by email. Organization membership is a separate
  table with `active`, `invited`, `suspended` and `removed` states. A token for
  an organization without an active membership is rejected with `403`.
- Login failures return one generic message for unknown email, wrong password,
  inactive account or inactive membership, so they do not disclose account
  existence. Existing users must prove their password when accepting an
  invitation to another organization.
- Authorization is permission-based. `app/security/authorization.py` maps each
  route and method to a permission; the principal's permissions are resolved
  from `user_roles → role_permissions → permissions` in the database. Roles are
  never trusted from the token or a request header.
- Default roles are `owner`, `admin`, `superadmin`, `operator`, `approver` and
  `member`. Only `owner` and `superadmin` receive `admin.access`, which is
  required to create global permissions.
- Role assignment requires `role.manage`. An administrator cannot grant the
  `owner` or `superadmin` role, and cannot suspend or remove an owner; only an
  owner or platform administrator can do that. A role can only contain
  permissions the actor already holds, so an administrator cannot create a
  role with `admin.access` and assign it to themselves.
- Login failures, lockouts, MFA enrollment/verification/reauthentication
  failures, refresh reuse, logout, password reset, email verification,
  membership changes, role changes, platform lifecycle actions and approval
  decisions are audited. Audit writes for failed security actions are committed
  before the error is raised.
- Credential endpoints are rate limited by IP and, where applicable, account or
  email. Buckets are stored in MySQL so limits survive process restarts and work
  across Passenger workers. Repeated login failures lock the account with
  capped exponential backoff; `USER_MANAGE` holders can clear the lock.
- MFA challenges are short-lived signed tokens. A successful challenge is
  consumed once through `revoked_access_tokens`; replay returns `401`. Recovery
  codes are Argon2id-hashed, single-use and shown once.
- WebAuthn challenges are random, stored server-side, bound to one user and
  purpose, expire after five minutes and are consumed once. Registration and
  deletion require the current password. Passkey public keys and signature
  counters are stored; private keys never leave the authenticator.
- Step-up tokens are short-lived JWTs bound to the user, organization and
  session. Platform lifecycle changes and tenant SMTP changes require one.
  Step-up tokens are not accepted for another session.
- Organization-level `mfa_required` is enforced in `get_principal`. A principal
  without an enabled authenticator can only read its profile, current
  organization and MFA endpoints until enrollment completes.
- Platform administration is not a tenant role. It requires the database
  `is_superuser` flag, and every lifecycle action writes an organization
  lifecycle event and an audit event.
- Email is queued in the same transaction as the business change. Delivery is
  retried with backoff by the `email-outbox` task; a provider failure cannot
  roll back or lose an invitation, reset or verification token.
- Tenant SMTP passwords are encrypted at rest with a domain-separated key and
  are never returned by the API. Outbox messages use a stable `Message-ID`
  across retries so receiving providers can de-duplicate. Delivery remains
  at-least-once.
- Forwarded headers are ignored unless `TRUST_FORWARDED_HEADERS=true` and the
  immediate peer is listed in `TRUSTED_PROXY_IPS`. This prevents a client from
  forging its IP to bypass rate limits.

### Input validation

- Every request body, path and query parameter is typed with Pydantic/FastAPI.
- Validation errors return `422` with location, message and type only. Raw input
  is not echoed, because it may contain secrets.
- Settings are validated at import time; invalid production configuration stops
  the process.
- SQL is built with SQLAlchemy expressions; no string concatenation of user
  input is used.
- `RequestBodyLimitMiddleware` rejects declared bodies above
  `MAX_REQUEST_BYTES` and buffers chunked bodies up to the same limit before
  routing. Endpoint-specific limits still apply to documents, CSV and webhooks.
- Agent and workforce tool arguments are validated against the tool's JSON
  schema before dispatch. Unknown tools, denied tools and arguments outside the
  caller's permission scope fail closed.
- LLM JSON schemas are size-bounded before provider calls.

### Outbound requests

- Connector and LLM HTTP clients use `PinnedHTTPTransport`. It resolves the
  host, rejects private, loopback, link-local and metadata addresses unless
  explicitly allowed, pins the validated IP for the connection and preserves
  the hostname for TLS verification.
- Redirects are not followed implicitly. Each redirect target must be validated
  by the caller.
- Provider base URLs require HTTPS unless `LLM_ALLOW_INSECURE_HTTP=true` in a
  development environment. Production rejects that flag.
- `CONNECTOR_ALLOW_PRIVATE_NETWORKS` and `LLM_ALLOW_PRIVATE_NETWORKS` are
  explicit opt-ins and must stay false on public deployments.
- Logs redact URL credentials, bearer tokens and provider-key prefixes.

### HTTP hardening

- `TrustedHostMiddleware` with an explicit allow-list.
- Request body size limits, request-id validation and a fixed JSON error
  envelope.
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
- [ ] `deploy/cpanel/audit_host.py` and `deploy/cpanel/check_env.py` pass on the target host
- [ ] Cron uses `deploy/cpanel/run_task.sh` with the absolute virtualenv Python and `site.env`
- [ ] Backups tested, including restore; see `deploy/cpanel/backup_database.sh` and `restore_database.sh`
- [ ] `CONNECTOR_ALLOW_PRIVATE_NETWORKS=false`, `CONNECTOR_ALLOW_INSECURE_HTTP=false` and `LLM_ALLOW_INSECURE_HTTP=false`
- [ ] `/metrics` is token-protected or intentionally returns 404
- [ ] Provider keys scoped to the minimum required permissions
- [ ] `alembic current` equals `305df85840d1` (or the current head) after deployment
- [ ] `EMAIL_TRANSPORT=smtp` configured and the `email-outbox` cron runs every minute
- [ ] `MFA_ENABLED=true`; decide whether each organization sets `mfa_required`
- [ ] `WEBAUTHN_RP_ID` is the production domain and `WEBAUTHN_ORIGIN` is the exact HTTPS origin
- [ ] `STEP_UP_TTL_MINUTES` is short (10 minutes by default)
- [ ] `TRUST_FORWARDED_HEADERS` is `false` unless the host proxy IPs are listed
- [ ] Platform operators are explicit, minimal and demoted after use

## Threat model (STRIDE summary)

| Threat | Current mitigation | Next step |
| --- | --- | --- |
| Spoofing | Signed JWT bound to a server-side session, active membership check, no header trust, TOTP MFA, WebAuthn passkeys, one-time challenges | Per-tenant identity-provider federation |
| Tampering | Pydantic validation, parameterized SQL, signed JWT, CSRF double submit | Tamper-evident audit storage |
| Repudiation | Request ids, structured logs, persisted audit events | Append-only audit retention and export |
| Information disclosure | Error sanitization, tenant-scoped queries and reference checks, secret masking | Per-tenant encryption keys for connector credentials |
| Denial of service | DB pool limits, health timeouts, database-backed rate limits, account lockout, body-size limits | Edge/WAF rate limiting and per-tenant quotas |
| Elevation of privilege | Database-resolved permissions, central route map, no client role trust, `is_superuser` platform gate, step-up re-authentication for sensitive changes | Tests for every new route and permission |

## Authentication roadmap

Implemented:

1. `POST /api/v1/auth/login` with Argon2 verification and generic error messages.
2. Short-lived access tokens plus rotating refresh tokens stored hashed.
3. Token revocation by `jti`, logout-all and per-session state.
4. Password reset with single-use, expiring tokens.
5. Organization invitations, membership states and role management.
6. CSRF protection for cookie-bearing refresh and logout calls.

Hardening delivered in Layer 05A:

1. ~~Rate limiting and lockout for credential endpoints.~~ Implemented in Layer
   05A with database-backed buckets.
2. ~~Optional MFA (TOTP) for administrators.~~ Implemented in Layer 05A,
   including organization-level enforcement and recovery codes.
3. ~~SMTP delivery for password reset, verification and invitation tokens.~~
   Implemented through the durable email outbox and `email-outbox` cron task.

Hardening delivered in Layer 05B:

1. ~~Per-session revocation.~~ Implemented in the API and security panel.
2. ~~Per-tenant SMTP and branding.~~ Implemented with encrypted credentials and
   a delivery dashboard.
3. ~~WebAuthn passkeys and step-up authentication.~~ Implemented with one-time
   server-side challenges and session-bound step-up tokens.

Remaining production hardening:

1. ~~Suspicious-login notifications.~~ Security events create administrator
   notifications; optional email alerts are controlled by
   `SECURITY_ALERT_EMAIL_ENABLED`.
2. Tamper-evident audit retention and export to object storage.
3. Per-tenant encryption keys for connector credentials.
4. Edge/WAF rate limiting and per-tenant quotas.
5. Identity-provider federation (SAML/OIDC) for enterprise tenants.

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

## Layer 11 LLM gateway security

- Provider API keys are encrypted with `CredentialCipher` and never returned
  by a schema. Rotation replaces the encrypted value and updates the rotation
  timestamp.
- Tenant, provider and routing-policy identifiers are resolved inside the
  authenticated organization. A cross-tenant provider or policy id returns
  `404` or `400`, never another tenant's record.
- Routing policies cannot silently change provider for a sensitive operation.
  Industrial investigations are sensitive by default and reject automatic
  fallback.
- Usage events store metadata, token counts, cost and normalized errors. They
  never store prompts, responses, credentials or raw provider bodies.
- Provider errors are normalized to stable categories; logs contain provider,
  category and organization only. Do not add prompt text to logs or error
  details.
- Provider base URLs are admin-managed. Treat them as outbound network policy:
  do not allow tenant users to set arbitrary internal targets in a deployment
  that exposes the service to untrusted administrators.
- Prompts and completions are customer data. Apply the tenant's retention and
  data-processing agreement before sending them to any provider.

## Reporting

Security issues should be reported privately to the Humisense security owner.
Do not open a public issue containing exploit details, credentials or customer
data.

## Milestone 05A–05E security audit additions

- Approval separation of duties: a requester cannot decide their own approval;
  the service returns `403` before any status transition.
- Token validation tests now cover wrong issuer, wrong signing algorithm,
  expiry, tampering and audience mismatch.
- Single-use token tests cover password-reset reuse, invitation reuse and MFA
  recovery-code reuse.
- Cross-tab logout uses `BroadcastChannel` and never broadcasts access or
  refresh tokens. Refresh-token rotation remains server-side and row-locked;
  two tabs can still race and revoke a family, which is documented as a known
  limitation rather than hidden.
- Canary credentials support a scoped API token or Windows credentials. Tokens
  are never logged, and the adapter fails closed on any non-`Good` Canary
  response. Do not expose a historian directly to the internet.
- CI adds `pip-audit`, `npm audit --audit-level=high` and TruffleHog.

The cPanel production procedure and current verification status are in
[`LAYER_16_CPANEL_DEPLOYMENT.md`](LAYER_16_CPANEL_DEPLOYMENT.md). Actual cPanel
deployment and restore verification remain blocked until a host is available.

Remaining security blockers are listed in
[`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md): tamper-evident audit export,
per-tenant encryption keys, edge quotas, enterprise identity federation and
real deployment/restore verification.
