# Layer 05A — Security completion report

> Historical report. WebAuthn/passkeys, step-up authentication, per-session
> revocation, per-tenant SMTP and code splitting were delivered in Layer 05B;
> see [`LAYER_05B_SECURITY_REPORT.md`](LAYER_05B_SECURITY_REPORT.md).

Date: 2026-12-05
Branch: `feat/layer-02-core-data-architecture`
Scope: authentication, authorization and multi-tenant security.

This layer extended the existing authentication slice. It did not rebuild the
session, refresh-token or permission foundation.

## Controls delivered

| Control | Implementation | Verification |
| --- | --- | --- |
| TOTP MFA | `app/security/mfa.py`, `app/services/mfa.py`, `user_mfa`, encrypted secrets | Enrollment, activation, challenge and one-time replay tests |
| Recovery codes | `mfa_recovery_codes`, Argon2id hashes, single use | Enroll/regenerate paths; codes shown once |
| Organization MFA policy | `organizations.mfa_required`, enforced in `get_principal` | Test proves a non-enrolled member is blocked |
| Email verification | Hashed single-use tokens, `/auth/verify-email`, resend endpoint | Existing auth tests plus frontend verify page |
| Session management | `auth_sessions`, session list, logout, logout-all, revoke-all on lifecycle changes | Auth tests and live `GET /auth/sessions` |
| Audit and security events | `audit_events`, `security_events`, admin notifications, optional alert email | Layer 05A tests and event writes in services |
| Permission enforcement | Central route map plus `require_permission(...)`; DB-resolved permissions | Existing auth/authorization suite |
| Multi-tenant isolation | `Principal.organization_id` only; organization-scoped repositories; platform gate | Existing cross-tenant tests plus platform 403 smoke |
| Credential rate limits | MySQL `rate_limit_buckets`; IP/account buckets; MFA enrollment and re-auth buckets | Layer 05A MFA tests and login tests |
| Account lockout | `users.locked_until`, capped exponential backoff, member unlock | Login tests and `USER_MANAGE` unlock route |
| Transactional email | `email_outbox`, `email_delivery_logs`, SMTP/console providers, cron task | Real outbox delivery test and live register/task smoke |
| Platform administration | `users.is_superuser`, `/api/v1/platform/organizations`, lifecycle history | Platform route returns 403 for a tenant owner; service writes audit/lifecycle/security events |
| Frontend security UX | Members panel, security panel, MFA enrollment, reset/verify/invitation pages | Typecheck, build and 27 Vitest tests |

## Data model and migration

Migration `2645bbcf9557` adds:

- `user_mfa`, `mfa_recovery_codes`
- `rate_limit_buckets`
- `email_outbox`, `email_delivery_logs`
- `security_events`, `organization_lifecycle_events`
- `users.last_login_ip`, `last_login_user_agent`, `failed_login_count`,
  `last_failed_login_at`, `locked_until`
- `organizations.status`, `archived_at`, `mfa_required`
- `email_verification_tokens.organization_id`/`action`
- `password_reset_tokens.organization_id`/`action`

Downgrade drops the new tables directly. Do not add `DROP INDEX` for an index
that backs a foreign key; MySQL rejects it.

## API surface added or extended

- `POST /auth/mfa/enroll`, `/activate`, `/disable`, `/verify`, `/recovery-codes`
- `GET /auth/sessions`
- `POST /auth/email-verification/resend`
- `POST /organizations/current/members/{id}/unlock`
- `POST /organizations/current/members/{id}/mfa-reset`
- `GET /organizations/current/members/{id}/permissions`
- `POST/DELETE /organizations/current/members/{id}/roles`
- `POST /organizations/current/invitations/{id}/resend|revoke`
- `GET /platform/organizations`
- `POST /platform/organizations/{id}/suspend|archive|activate|reactivate`
- `GET /platform/organizations/{id}/history`

## Verification results

```text
ruff check .                          passed
pytest -q                             112 passed, 1 deprecation warning
npm run typecheck                     passed
npm test -- --run                     27 passed in 6 files
npm run build                         passed (548 kB JS chunk warning)
alembic current                       2645bbcf9557 (head)
alembic check                         no new upgrade operations
alembic downgrade -1 / upgrade head   passed
uvicorn app.main:app                  started; database_connected
GET /api/v1/health/live               200
GET /api/v1/health/ready              200, database ok
GET /api/v1/meta                      200
Vite proxy /api/v1/health             200
register + email-outbox task          201; outbox sent; encrypted context cleared
GET /auth/sessions                    200
GET /auth/me                          200
GET /platform/organizations           403 for a non-superuser tenant owner
npm audit --omit=dev                 0 vulnerabilities
pip check                            no broken requirements
```

The local development database was reset during migration verification. This
was a disposable workspace database, not a production system.

## Known issues

1. **Email is at-least-once.** If SMTP accepts a message and the connection then
   times out, the retry can send a duplicate. There is no provider-side
   idempotency key.
2. **Console transport is the default.** Production must set
   `EMAIL_TRANSPORT=smtp` and the SMTP settings. Otherwise mail is logged as
   metadata and never delivered.
3. **Platform break-glass is not independent of tenant state.** A superuser still
   needs an active organization membership to obtain a principal. If their home
   organization is suspended or archived, they need another active organization
   or direct database intervention. A dedicated platform identity is future
   work.
4. **No WebAuthn/passkeys.** TOTP is the only second factor.
5. **No per-session revocation UI.** The API lists sessions and supports
   logout-all; per-session revoke is not exposed.
6. **No platform administration UI.** Platform lifecycle routes are API-only.
7. **Proxy trust is explicit.** Behind cPanel or another reverse proxy, set
   `TRUST_FORWARDED_HEADERS=true` and list the immediate proxy IPs in
   `TRUSTED_PROXY_IPS`. Otherwise rate limiting uses the direct peer address.
8. **Frontend bundle warning.** The main JS chunk is 548 kB; code splitting is
   pending.
9. **Frontend tests are focused.** Members/security panels and the MFA
   enrollment page are typechecked and built, but only the login MFA challenge
   has an interaction test.
10. **Working tree is uncommitted.** The branch contains prior-layer changes and
    this layer's changes. No commit or pull request was created.

## Remaining work

- WebAuthn/passkeys and step-up authentication for sensitive actions.
- Per-session revocation and a session-management UI.
- Platform administration UI with explicit break-glass procedure.
- Per-tenant SMTP and branding.
- Provider idempotency and a delivery dashboard for the email outbox.
- Route-level code splitting to remove the 500 kB chunk warning.
- End-to-end browser tests for MFA, email verification, password reset and
  invitation acceptance.

## Key files

Backend security and identity:

- `backend/app/api/deps.py`
- `backend/app/api/v1/endpoints/{auth,organizations,platform}.py`
- `backend/app/security/{authorization,csrf,encryption,mfa,request}.py`
- `backend/app/services/{auth,email,mfa,permissions,platform,security}.py`
- `backend/app/models/{auth,email,membership,security}.py`
- `backend/app/repositories/{auth,email,membership,security}.py`
- `backend/app/email/{provider,templates}.py`
- `backend/alembic/versions/2645bbcf9557_layer_05a_security_and_email.py`

Frontend:

- `frontend/src/providers/auth-provider.tsx`
- `frontend/src/components/auth/require-auth.tsx`
- `frontend/src/components/settings/{members-panel,security-panel}.tsx`
- `frontend/src/pages/{mfa-enrollment,forgot-password,reset-password,verify-email,accept-invitation}.tsx`
- `frontend/src/lib/api/{auth,members}.ts`

Tests:

- `backend/tests/test_security_layer.py`
- `backend/tests/test_auth.py`
- `frontend/src/pages/login.test.tsx`

Documentation:

- `README.md`
- `docs/SECURITY.md`
- `docs/DEPLOYMENT.md`
- `docs/ARCHITECTURE.md`
- `docs/IMPLEMENTATION_LOG.md`
- `docs/DEVELOPMENT_TRACKER.md`
