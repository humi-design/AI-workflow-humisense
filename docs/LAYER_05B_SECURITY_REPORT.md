# Layer 05B — Tenant Security Hardening Report

Date: 2026-12-05
Branch: `feat/layer-02-core-data-architecture`

## Scope

Layer 05B completes the follow-up work from the Layer 05A security audit. It
extends the existing authentication system; it does not replace it.

Delivered:

- WebAuthn passkeys (registration, listing, deletion, passwordless sign-in).
- Short-lived, session-bound step-up re-authentication.
- Step-up guards on platform organization lifecycle actions and tenant SMTP
  changes.
- Per-tenant SMTP, sender identity and email branding.
- Transactional email outbox statistics, listing and manual retry.
- Per-session revocation in the API and settings UI.
- Frontend security, email/branding and platform administration panels.
- Route-level code splitting for the frontend.
- Browser E2E coverage with Playwright.

## Data model

Migration `a1b2c3d4e5f6_layer_05b_tenant_security` adds:

| Object | Purpose |
| --- | --- |
| `organizations.smtp_*` | Optional tenant SMTP relay and encrypted password |
| `organizations.email_from_*` | Tenant sender identity |
| `organizations.brand_*` | Tenant email branding |
| `webauthn_credentials` | Public keys, transports, sign counter, last use |
| `webauthn_challenges` | One-time registration/authentication challenges |

The migration has a tested downgrade that drops both passkey tables and the
tenant email/branding columns.

## Security properties

- Passkey challenges are random, server-side, purpose-bound, user-bound,
  single-use and expire after five minutes.
- Passkey registration and deletion require the current password.
- Step-up tokens are JWTs bound to the user, organization and session with a
  configurable short TTL (`STEP_UP_TTL_MINUTES`, default 10).
- Step-up is checked by a dependency, not by the frontend.
- Tenant SMTP passwords are encrypted with `SensitiveDataCipher` and never
  returned by API schemas.
- Outbox delivery uses a stable `Message-ID` across retries; delivery remains
  at-least-once.
- Tenant and user scope still comes only from the signed session. No new route
  reads a tenant, user or role from a request header.

## Verification

| Check | Result |
| --- | --- |
| Backend tests | 115 passed |
| Frontend unit tests | 27 passed |
| Browser E2E | 2 passed (Chromium) |
| Frontend typecheck | Passed |
| Frontend production build | Passed |
| Backend lint | `ruff check .` passed |
| Alembic head | `a1b2c3d4e5f6` |
| Alembic drift | No new upgrade operations |
| Alembic round trip | Downgrade to `2645bbcf9557` and upgrade back passed |
| Health endpoints | Liveness, readiness and meta returned `200` |
| Dependency audit | `npm audit` reports 0 vulnerabilities |

## Residual risks

- Passkey support depends on browser WebAuthn and correct `WEBAUTHN_RP_ID` /
  `WEBAUTHN_ORIGIN` configuration.
- Email delivery is at-least-once. A provider timeout after acceptance can
  produce a duplicate despite `Message-ID` hints.
- Step-up tokens are bearer tokens inside the authenticated session; an XSS
  compromise can still act for the token lifetime. The frontend keeps them in
  memory only.
- Tamper-evident audit export, per-tenant encryption keys, edge quotas and
  enterprise identity federation remain future work.
