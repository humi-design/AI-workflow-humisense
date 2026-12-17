# Development Tracker — Layers 00–05F

Audit date: 2026-12-07
Repository: `AI-workflow-humisense`
Branch audited: `feat/layer-02-core-data-architecture`
Audit rule: a feature is only **COMPLETE** when the implementation exists and was verified end-to-end. A layer prompt being executed is not evidence of completion.

## Post-audit implementation update (2026-12-05)

The audit below records the repository **before** Layer 01 was implemented. It is
kept as the historical baseline. The authentication, authorization and identity
workstream has since been implemented and verified:

| Area | Current status | Evidence |
|---|---|---|
| Registration, login, logout | COMPLETE | `backend/app/api/v1/endpoints/auth.py`, `tests/test_auth.py` |
| Access and refresh tokens | COMPLETE | Server-side `auth_sessions`, `sid` claim, hashed refresh tokens, rotation and reuse detection |
| Revocation | COMPLETE | `revoked_access_tokens` checked on every request; logout and logout-all |
| Password reset and email verification | COMPLETE | Single-use hashed tokens, session revocation, transactional email outbox and SMTP/console delivery |
| Organization membership | COMPLETE | `organization_memberships`, invitations, active-membership checks |
| Organization switching | COMPLETE | `POST /api/v1/auth/switch-organization`, frontend org switcher |
| Permission-based authorization | COMPLETE | Database-resolved permissions and central route map in `app/security/authorization.py` |
| Role escalation guards | COMPLETE | `role.manage` required; owner/superadmin grants and privileged custom roles restricted to actors holding those permissions |
| Audit logging | COMPLETE for auth/security/approvals/connectors | Login failures, refresh reuse, logout, resets, membership/role changes and approval decisions |
| Protected frontend routes | COMPLETE | `AuthProvider`, `RequireAuth`, `/login`, `/register`, in-memory access token, refresh bootstrap |
| Security tests | COMPLETE | Backend auth/session/authorization suite plus frontend sign-in and MFA integration tests |
| TOTP MFA and recovery codes | COMPLETE | `services/mfa.py`, `security/mfa.py`, `user_mfa`, `mfa_recovery_codes`; one-time challenge and organization enforcement |
| Credential rate limiting and lockout | COMPLETE | `rate_limit_buckets`, `RateLimiter`, `users.locked_until`; MFA enrollment/re-auth limited too |
| Transactional email outbox | COMPLETE | `email_outbox`, `email_delivery_logs`, `email-outbox` cron task, SMTP/console providers |
| Security events and notifications | COMPLETE | `security_events`, admin notifications, optional email alerts |
| Platform tenant lifecycle | COMPLETE | `users.is_superuser`, `/api/v1/platform/organizations`, audit + lifecycle history |
| Frontend security UX | COMPLETE | Members and security panels, MFA enrollment, passkeys, active sessions, tenant email/branding, platform administration, forgot/reset/verify/invitation pages |
| WebAuthn passkeys | COMPLETE | `services/passkeys.py`, `webauthn_credentials`, `webauthn_challenges`, `/auth/passkeys/*`, passkey sign-in |
| Step-up authentication | COMPLETE | `STEP_UP_TTL_MINUTES`, `/auth/step-up`, session-bound token, guarded platform and tenant SMTP actions |
| Tenant email and branding | COMPLETE | Encrypted tenant SMTP, sender identity, branding, outbox dashboard and retry |
| Per-session revocation | COMPLETE | `DELETE /auth/sessions/{id}`, security panel session list |
| Browser E2E | COMPLETE | Playwright covers unauthenticated redirect, tenant registration and security/email/platform panels |

Current verification snapshot (after the 05A–05E audit):

| Check | Result |
|---|---|
| Backend tests | **127 passed** |
| Frontend tests | **27 passed** in 6 files |
| Browser E2E | **2 passed** (Playwright + Chromium) |
| npm audit | **0 vulnerabilities** (Vitest upgraded to 5.1.2) |
| Frontend typecheck/build | Passed |
| Backend lint | `ruff check .` passed |
| Alembic head | `b2c3d4e5f6a7` |
| Alembic drift | `alembic check` reported no new upgrade operations |
| Alembic round trip | `b2c3d4e5f6a7 → a1b2c3d4e5f6 → b2c3d4e5f6a7` passed |
| Backend startup | `uvicorn` startup completed |
| Liveness / readiness / meta | `200` / `200` / `200` |
| Database tables | 46 total: 45 business tables plus `alembic_version` |

Layer 05A delivered rate limiting, MFA, SMTP delivery and the frontend
member/security UI. Layer 05B delivered WebAuthn passkeys, step-up
authentication, per-session revocation, per-tenant SMTP/branding and platform
administration UI. The 05A–05E audit added self-approval denial, Canary Read API
adapter fixtures, live Inbox mutations, cross-tab logout, additional security
tests and a complete release-engineering documentation set.

Layer 05F completed the product surface: operational REST polling with SSRF
guards, the connector catalog and detail UI, document upload/version/download,
knowledge records, people and department management, task comments and audit
activity, the audit trail with CSV/JSON export, an idempotent production-guarded
demo seed, frontend lint/build tooling, and a 127-test backend suite. See
[`MASTER_MILESTONE_AUDIT.md`](MASTER_MILESTONE_AUDIT.md) and
[`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md).

---

## Status definitions

| Status | Meaning |
|---|---|
| COMPLETE | Implemented and verified with executed tests or a live runtime check. |
| PARTIAL | Some implementation exists, but material functionality, integration or verification is missing. |
| MISSING | No implementation exists. |
| BROKEN | Implemented but failing. |
| MOCKED | Behaviour is simulated with demo data or a stub. |
| UNVERIFIED | Code exists but there is no dedicated test or runtime evidence confirming it works. |

## Priority definitions

| Priority | Meaning |
|---|---|
| P0 | Security, tenant isolation or core product blocker. Must be fixed before any production use. |
| P1 | Required for the layer to be considered complete. |
| P2 | Important hardening, UX or operational improvement. |

## Historical audit verification snapshot (pre-implementation)

| Check | Result |
|---|---|
| Backend lint | `ruff check .` passed |
| Backend tests | **91 passed**, 1 Starlette `httpx` deprecation warning |
| Backend test database | Real MySQL 8, `humisense_test` |
| Frontend typecheck | `npm run typecheck` passed |
| Frontend tests | **25 passed** in 5 files |
| Frontend build | `npm run build` passed |
| Alembic state | `e0c97c9772f2 (head)` |
| Alembic drift | `alembic check` reported no new upgrade operations |
| Alembic round trip | `downgrade -1` → `upgrade head` passed |
| Backend startup | `uvicorn` started; log contained `database_connected` |
| Liveness | `GET /api/v1/health/live` → `200` |
| Readiness | `GET /api/v1/health/ready` → `200`, MySQL `ok` |
| Metadata | `GET /api/v1/meta` → `200` |
| Vite proxy | `GET http://127.0.0.1:5173/api/v1/health` → `200` |
| Database tables | 31 total: 30 business tables plus `alembic_version` |
| Seed data | None. No fake users, passwords or tenant records were seeded. |

---

## 1. Audit matrix

### Layer 00 — Repository foundation

| ID | Feature | Status | Priority | Files, API and tables | Frontend integration | Tests / actual result | Gaps and security |
|---|---|---|---|---|---|---|---|
| L00-01 | React / Vite / TypeScript | COMPLETE | P0 | `frontend/package.json`, `frontend/vite.config.ts`, `frontend/tsconfig*.json`, `frontend/src/main.tsx`, `frontend/src/App.tsx` | Application shell renders; routes defined | `npm run typecheck` passed; `npm test -- --run` 25 passed; `npm run build` passed | None material. |
| L00-02 | FastAPI application | COMPLETE | P0 | `backend/app/main.py`, `backend/app/application.py`, `backend/app/api/v1/router.py` | Vite proxy calls `/api/v1` | Backend started with `uvicorn`; health endpoints returned `200` | None material. |
| L00-03 | MySQL connection | COMPLETE | P0 | `backend/app/database/session.py`, `backend/app/core/config.py` | Readiness card shows MySQL status | `GET /api/v1/health/ready` returned `200` with `database.status=ok`; `test_database.py` 8 passed | Docker CLI access was denied in the audit shell, but the running MySQL instance was reachable through the application and tests. |
| L00-04 | SQLAlchemy async data layer | COMPLETE | P0 | `backend/app/database/base.py`, `backend/app/database/session.py`, `backend/app/repositories/*` | Indirect through API | `test_database.py` 8 passed; `test_core_data.py` 11 passed | None material. |
| L00-05 | Alembic migrations | COMPLETE | P0 | `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/versions/*` | Indirect | `alembic current`, `alembic check`, downgrade and upgrade all passed | Migration history includes three revisions; no drift detected. |
| L00-06 | Environment configuration | COMPLETE | P0 | `backend/app/core/config.py`, `backend/.env.example`, `frontend/.env.example` | `VITE_API_BASE_URL`, `VITE_DEV_API_TARGET` | `test_config.py` 17 passed | No `.env` files are tracked; `.gitignore` protects them. |
| L00-07 | Structured logging | COMPLETE | P1 | `backend/app/core/logging.py`, `backend/app/core/middleware.py` | Request IDs exposed through API responses | Startup and request logs observed; request-ID tests in `test_health.py` passed | JSON and console formats available. No log shipping configured. |
| L00-08 | Centralized exception handling | COMPLETE | P0 | `backend/app/core/errors.py`, `backend/app/core/middleware.py` | API client normalizes error envelope | `test_errors.py` 4 passed; health tests cover unknown routes and headers | Error payloads hide raw validation input and unhandled exception details. |
| L00-09 | Health and readiness endpoints | COMPLETE | P0 | `backend/app/api/v1/endpoints/health.py`, `backend/app/services/system.py`, `backend/app/schemas/health.py` | `SystemStatusCard` and modules page | `test_health.py` 11 passed; live `200`; ready `200`; DB latency `1.31 ms` | Readiness depends on MySQL only. No external LLM/connector dependency checks. |
| L00-10 | Frontend/backend API communication | COMPLETE | P0 | `frontend/src/lib/api/client.ts`, `frontend/src/lib/api/health.ts`, `frontend/vite.config.ts` | Typed fetch client, TanStack Query provider, Vite proxy | `client.test.ts` 7 passed; Vite proxy returned `200` | Client supports timeout, error envelope and allowed 503 bodies. |
| L00-11 | Initial automated tests | COMPLETE | P0 | `backend/tests/*`, `frontend/src/**/*.test.ts(x)` | Shell and status card tests | Backend 91 passed; frontend 25 passed | The suite is strong for Layer 00 but does not cover missing Layer 01 auth flows. |

### Layer 01 — Authentication, authorization and security

| ID | Feature | Status | Priority | Files, API and tables | Frontend integration | Tests / actual result | Gaps and security |
|---|---|---|---|---|---|---|---|
| L01-01 | Registration | MISSING | P0 | No auth router or registration service. Relevant existing pieces: `backend/app/models/user.py`, `backend/app/repositories/user.py`, `backend/app/security/passwords.py` | No registration page or form | No test exists | Users can only be created directly through repositories in tests. There is no public onboarding path. |
| L01-02 | Login | MISSING | P0 | No `/auth/login` route. Existing primitives: `backend/app/security/tokens.py`, `backend/app/security/passwords.py` | No login page; profile menu has a disabled “Sign in” item | No test exists | No credential verification endpoint, no brute-force protection, no session cookie. |
| L01-03 | Password hashing | COMPLETE | P0 | `backend/app/security/passwords.py` | Not used because login is missing | `test_security.py` 11 passed, including hash roundtrip, minimum length and malformed-hash fail-closed | Argon2id via `pwdlib`; minimum length 10. Not yet wired into an auth flow. |
| L01-04 | Access tokens | PARTIAL | P0 | `backend/app/security/tokens.py`, `backend/app/api/deps.py`, `backend/app/security/context.py` | Frontend only reads a token from `sessionStorage`; no token acquisition | Token roundtrip, expiry, tampering, audience and missing-org tests passed | Tokens are minted only in tests/tools. No `/auth/login` or `/auth/token` endpoint. `jti` exists but is not stored or revocable. |
| L01-05 | Refresh token rotation | MISSING | P0 | No refresh-token model, table, service or route | No refresh handling | No test exists | Sessions cannot survive access-token expiry. Rotation/reuse detection is absent. |
| L01-06 | Token revocation | MISSING | P0 | No revocation table, `jti` denylist or token-version column | No revocation UI or API | No test exists | A stolen access token remains valid until expiry. Default TTL is 30 minutes, configurable up to 24 hours. |
| L01-07 | Logout | MISSING | P0 | No logout route or session service | Profile menu has no logout action | No test exists | No server-side session invalidation and no client cleanup flow beyond manual `sessionStorage` removal. |
| L01-08 | Organization membership | MISSING | P0 | `backend/app/models/user.py` stores one `organization_id`; no membership table | No membership management | No test exists | A user cannot belong to multiple organizations. There is no invitation, membership role or membership verification model. |
| L01-09 | Organization switching | MISSING | P0 | No switch endpoint or membership lookup | `frontend/src/components/shell/org-switcher.tsx` switches demo organizations in local React state only | No test exists | The UI explicitly says tenant scope comes from the signed session, but no session or switch endpoint exists. |
| L01-10 | Role-based permissions | PARTIAL | P0 | `backend/app/models/identity.py`, `backend/app/services/identity.py`, `backend/app/api/v1/endpoints/identity.py`, `backend/app/api/deps.py`; tables `roles`, `permissions`, `role_permissions`, `user_roles` | Settings shows a demo member/role view | `test_api_work.py` 9 passed, including admin/superadmin guard tests | Only `admin` and `superadmin` role claims are checked. Permissions are stored but never enforced. Any authenticated user can decide approvals and manage connectors. |
| L01-11 | Tenant isolation | PARTIAL | P0 | `backend/app/repositories/base.py`, all tenant-aware repositories, `backend/app/security/context.py`; all business tables carry `organization_id` | API calls use token-derived org; UI has no real org selection | Cross-tenant tests passed for work items, employees, source events, notifications, connectors and telemetry | Data-layer isolation is well tested. Identity-level isolation is incomplete: `get_principal` does not check user existence, active status or organization membership. `ensure_organization_access` exists but is unused by routes. |
| L01-12 | Protected frontend routes | MISSING | P0 | `frontend/src/App.tsx`, `frontend/src/components/layout/app-shell.tsx`, `frontend/src/lib/api/session.ts` | All routes render without authentication | No route-guard tests | Unauthenticated users see the full shell and demo data. There is no login redirect, 401 handling or auth provider. |
| L01-13 | Session restoration | PARTIAL | P0 | `frontend/src/lib/api/session.ts`, `frontend/src/lib/hooks/use-workspace-data.ts` | Reads/writes an access token in `sessionStorage` | No dedicated test | No refresh token, no `/auth/me`, no token validation, no user/org bootstrap. Shell always renders `demoUser` and `demoOrganization`. An expired or rejected token silently falls back to demo data instead of redirecting to login. |
| L01-14 | Audit logging | PARTIAL | P0 | `backend/app/models/operations.py`, `backend/app/services/operations.py`, `backend/app/api/v1/endpoints/operations.py`; table `audit_events` | No audit UI | Connector audit events are asserted in `test_connectors.py`; no auth audit tests | Audit writes exist only for connector lifecycle and ingestion. Registration, login, logout, role changes, approvals, work-item changes and task transitions are not audited. `AuditService.record` does not populate the model's IP-address or user-agent fields. Any authenticated user can read all organization audit events. |
| L01-15 | Security tests | PARTIAL | P0 | `backend/tests/test_security.py`, `backend/tests/test_api_work.py`, `backend/tests/test_health.py` | No frontend auth tests | 11 security tests and 9 API tests passed | Tests cover hashing, JWT validation, 401/403, tenant scoping and header spoofing. They do not cover registration, login, refresh rotation, revocation, logout, membership, inactive users or permission enforcement. |

### Layer 02 — Core data architecture

All 24 requested entities have SQLAlchemy models and Alembic-created tables. The backend data architecture is substantially present. Product-level completion is lower because most entities have no UI, and several have incomplete CRUD or no dedicated tests.

| ID | Feature | Status | Priority | Files, API and tables | Frontend integration | Tests / actual result | Gaps and security |
|---|---|---|---|---|---|---|---|
| L02-01 | Organization | PARTIAL | P0 | `backend/app/models/organization.py`, `backend/app/repositories/organization.py`; table `organizations` | Settings organization card is demo data | `test_database.py` covers create/lookup/cascade; no API test | No `/organizations` API, no update/archive, no membership. |
| L02-02 | User | PARTIAL | P0 | `backend/app/models/user.py`, `backend/app/repositories/user.py`; table `users` | No user management UI; profile is demo | Repository tests in `test_database.py`; no user API test | No user CRUD, invitation, deactivation or password-reset API. Single-organization design blocks switching. |
| L02-03 | Roles and permissions | PARTIAL | P0 | `backend/app/models/identity.py`, `backend/app/services/identity.py`, `backend/app/api/v1/endpoints/identity.py`; tables `roles`, `permissions`, `role_permissions`, `user_roles` | Settings member/role view is demo | `test_api_work.py` admin guard tests passed | No permission enforcement, no role update/delete, no role-permission listing route, no assignment removal. Role claims are trusted from the JWT and not rechecked against the database. |
| L02-04 | Departments | PARTIAL | P1 | `backend/app/models/people.py`, `backend/app/services/people.py`, `backend/app/api/v1/endpoints/people.py`; table `departments` | No department UI | Repository uniqueness test in `test_core_data.py`; no API test | Create/list/get only. No update, archive or delete. No frontend. |
| L02-05 | Employees | PARTIAL | P1 | `backend/app/models/people.py`, `backend/app/services/people.py`, `backend/app/api/v1/endpoints/people.py`; table `employees` | No employee UI; workforce page is agent demo | Cross-tenant reference test passed; no employee API test | Create/list/get only. No update, terminate, rehire or delete. No frontend. |
| L02-06 | Connectors | PARTIAL | P1 | `backend/app/models/integration.py`, `backend/app/services/connectors.py`, `backend/app/api/v1/endpoints/connectors.py`, `backend/app/connectors/*`; tables `connectors`, `connector_runs`, `connector_deliveries`, `connector_quarantines` | Settings Connections tab lists live connectors when a token exists | `test_connectors.py` 8 passed; CSV, webhook, dedupe, quarantine, retry and prepared adapters covered | Backend is strong. Missing create/connect/upload/quarantine UI and admin-only authorization. Any authenticated user can manage connectors. |
| L02-07 | Connected accounts | UNVERIFIED | P1 | `backend/app/models/integration.py`, `backend/app/services/integration.py`, `backend/app/api/v1/endpoints/integrations.py`; table `connected_accounts` | None | No dedicated test | Create/list only. No update/delete. Code exists but was not exercised. |
| L02-08 | Source events | PARTIAL | P1 | `backend/app/models/integration.py`, `backend/app/services/integration.py`, `backend/app/api/v1/endpoints/integrations.py`; table `source_events` | None | Idempotency and work-item conversion tests passed in `test_core_data.py` and `test_api_work.py` | No frontend event browser. No update/delete. |
| L02-09 | Work items | PARTIAL | P0 | `backend/app/models/work.py`, `backend/app/services/work.py`, `backend/app/api/v1/endpoints/work.py`; table `work_items` | Inbox create/list and home list are live/demo-fallback | CRUD and cross-tenant tests passed in `test_api_work.py` | API has full CRUD; UI only creates/lists. No edit, status transition or delete UI. |
| L02-10 | Tasks | PARTIAL | P0 | `backend/app/models/work.py`, `backend/app/services/work.py`, `backend/app/api/v1/endpoints/work.py`; table `tasks` | Home shows demo tasks only | Task lifecycle and transition tests passed | No live task UI, no assignment UI, no audit trail for transitions. |
| L02-11 | AI executions | PARTIAL | P1 | `backend/app/models/work.py`, `backend/app/services/work.py`, `backend/app/api/v1/endpoints/work.py`; table `ai_executions` | None | Start/complete tests passed in `test_api_work.py` | Backend lifecycle exists. No UI and no actual LLM invocation is wired to execution records. |
| L02-12 | Approvals | PARTIAL | P0 | `backend/app/models/work.py`, `backend/app/services/work.py`, `backend/app/api/v1/endpoints/work.py`; table `approvals` | Home and inbox display approvals; no decision UI | Requester/decider/result tests passed | Any authenticated user can approve or reject, including their own request. No approver permission, no separation of duties, no audit event. |
| L02-13 | Conversations | PARTIAL | P1 | `backend/app/models/collaboration.py`, `backend/app/services/collaboration.py`, `backend/app/api/v1/endpoints/collaboration.py`; table `conversations` | Copilot/Companion pages use demo content, not the API | Ordering and tenant tests passed | No conversation UI, no archive/delete, no AI integration. |
| L02-14 | Messages | PARTIAL | P1 | `backend/app/models/collaboration.py`, `backend/app/services/collaboration.py`, `backend/app/api/v1/endpoints/collaboration.py`; table `messages` | No live message UI | Ordered append and tenant tests passed | No streaming, no edit/delete, no live chat integration. |
| L02-15 | Documents | UNVERIFIED | P1 | `backend/app/models/collaboration.py`, `backend/app/services/collaboration.py`, `backend/app/api/v1/endpoints/collaboration.py`; table `documents` | None | No dedicated test | Create/list/get only. No upload/storage, update/delete or UI. Code was not exercised by the suite. |
| L02-16 | Machines | PARTIAL | P1 | `backend/app/models/industrial.py`, `backend/app/services/industrial.py`, `backend/app/api/v1/endpoints/industrial.py`; table `machines` | Production page reads live machines when token exists | Creation and listing covered in industrial API test | No update/delete, no detail page, no maintenance history. |
| L02-17 | Production lines | PARTIAL | P1 | `backend/app/models/industrial.py`, `backend/app/services/industrial.py`, `backend/app/api/v1/endpoints/industrial.py`; table `production_lines` | Production page reads live lines when token exists | Creation and listing covered in industrial API test | No update/delete, no line detail or OEE configuration. |
| L02-18 | Industrial tags | PARTIAL | P1 | `backend/app/models/industrial.py`, `backend/app/services/industrial.py`, `backend/app/api/v1/endpoints/industrial.py`; table `industrial_tags` | None | Creation and listing covered in industrial API test | No update/delete, no tag browser, no mapping UI. |
| L02-19 | Sensor readings | PARTIAL | P1 | `backend/app/models/industrial.py`, `backend/app/services/industrial.py`, `backend/app/api/v1/endpoints/industrial.py`; table `sensor_readings` | None | Create and list-by-tag tests passed | No time-series query API beyond tag listing, no retention policy, no chart UI. |
| L02-20 | Anomalies | PARTIAL | P1 | `backend/app/models/industrial.py`, `backend/app/services/industrial.py`, `backend/app/api/v1/endpoints/industrial.py`; table `anomalies` | Production page displays live anomalies when available | Creation/list test passed; update endpoint untested | No delete, no assignment workflow, no audit trail, no acknowledgement UI. |
| L02-21 | Recommendations | PARTIAL | P1 | `backend/app/models/industrial.py`, `backend/app/services/industrial.py`, `backend/app/api/v1/endpoints/industrial.py`; table `recommendations` | None | Service creation test passed; update endpoint untested | No UI, no approval linkage enforcement beyond optional FK, no delete. |
| L02-22 | Audit events | PARTIAL | P0 | `backend/app/models/operations.py`, `backend/app/services/operations.py`, `backend/app/api/v1/endpoints/operations.py`; table `audit_events` | None | Connector audit events asserted; no auth/approval audit tests | Read-only API. Write coverage is limited to connectors. Any authenticated user can read organization audit history. |
| L02-23 | Notifications | PARTIAL | P1 | `backend/app/models/operations.py`, `backend/app/services/operations.py`, `backend/app/api/v1/endpoints/operations.py`; table `notifications` | Topbar reads live notifications when token exists | User-scoping and update tests passed | No create API or event-driven generation. No mark-all-read or dismiss UI. |
| L02-24 | Knowledge records | UNVERIFIED | P2 | `backend/app/models/collaboration.py`, `backend/app/services/collaboration.py`, `backend/app/api/v1/endpoints/collaboration.py`; table `knowledge_records` | None | No dedicated test | Create/list/get only. No update/delete, search, embedding pipeline or UI. |

---

## 2. Remediation tracker

### Layer 01 remediation

| ID | Feature | Exact implementation steps | Tests required | Completion criteria |
|---|---|---|---|---|
| L01-01 | Registration | Add an auth router and service. Create organization + owner user in one transaction. Validate email, organization slug and password strength. Hash with `hash_password`. Return access and refresh tokens. Add rate limiting and duplicate-email handling. | Registration success, duplicate email, weak password, invalid slug, rollback on failure, audit event. | A new organization and owner can register; no plaintext password is stored; response issues usable tokens; duplicate and invalid requests fail safely. |
| L01-02 | Login | Add `POST /auth/login` accepting organization slug/email/password. Verify active user and password. Load roles from `user_roles`, not only from token claims. Issue access and refresh tokens. Add generic failure messages and rate limiting. | Valid login, wrong password, unknown email, inactive user, wrong organization, audit event. | Valid credentials return access/refresh tokens and user/org context; invalid credentials return a generic 401; login is audited. |
| L01-04 | Access tokens | Keep `create_access_token`; add an issuance service that derives roles from the database. Add `/auth/me` to return current user and organization. Store `jti` for revocation checks. | Token issuance, `/auth/me`, inactive user rejection, role refresh, expired token rejection. | Tokens are issued only by an authenticated flow; every request resolves a real, active user and organization. |
| L01-05 | Refresh token rotation | Add `refresh_tokens` table with hashed token, family id, expiry, revoked-at and replaced-by. Add `POST /auth/refresh`. Rotate on every use; detect reuse and revoke the family. Store refresh token in an HttpOnly, Secure, SameSite cookie. | Rotation success, expired refresh, reuse detection, family revocation, cookie flags. | Access tokens can be renewed without re-login; reused refresh tokens revoke the session family. |
| L01-06 | Token revocation | Add `jti` denylist or token-version column. Check revocation in `get_principal`. Add `POST /auth/revoke` and logout integration. | Revoked access token rejected, revoked refresh token rejected, revocation survives restart. | A revoked token is rejected immediately; revocation is persisted in MySQL. |
| L01-07 | Logout | Add `POST /auth/logout`. Revoke refresh token family and current access token `jti`. Clear cookies. Add frontend logout action and redirect. | Logout clears session, token rejected after logout, idempotent logout. | Logout invalidates server-side session and returns the UI to the login page. |
| L01-08 | Organization membership | Add `organization_memberships` table with `organization_id`, `user_id`, status, joined_at and unique constraint. Migrate existing `users.organization_id` into memberships. Add membership service and endpoints. | Membership create/list/remove, duplicate membership, cross-tenant membership rejection. | A user can belong to multiple organizations; membership is the authority for tenant access. |
| L01-09 | Organization switching | Add `POST /auth/switch-organization` that validates membership and issues a new access token for the selected organization. Wire `OrgSwitcher` to the API and refresh workspace queries. | Switch success, non-member rejection, inactive organization rejection, frontend switch test. | Switching changes tenant scope only after server-side membership validation. |
| L01-10 | Role-based permissions | Add a `require_permission(code)` dependency. Load role permissions from MySQL. Protect connector management, approvals, audit reads, role administration and destructive operations. Add role update/delete and assignment removal. | Permission granted/denied, role change reflected on next request, admin-only connector management, approver-only approval decisions. | Every sensitive route enforces a named permission; role claims alone are insufficient. |
| L01-11 | Tenant isolation | Make `get_principal` load the user and membership from MySQL; reject inactive users and inactive organizations. Use `ensure_organization_access` for resource checks. Add tests for forged org claims and cross-tenant IDs. | Inactive user, inactive org, non-member org claim, cross-tenant read/write, membership removal. | Tenant identity is derived from a verified user-membership record, not only a JWT claim. |
| L01-12 | Protected frontend routes | Add an auth provider, login page, registration page and `ProtectedRoute`. Redirect unauthenticated users to `/login`. Handle 401 by clearing session and redirecting. Add role-aware navigation. | Unauthenticated redirect, authenticated render, expired-token redirect, logout redirect. | No workspace route renders without a valid session. |
| L01-13 | Session restoration | Bootstrap from an HttpOnly refresh cookie or `/auth/me` on load. Store only non-sensitive user/org display data in memory. Add silent refresh and expiry handling. | Reload restores session, expired access refreshes, failed refresh logs out, no token in local storage. | A page reload restores the authenticated session without exposing refresh tokens to JavaScript. |
| L01-14 | Audit logging | Record auth events, role changes, connector changes, approval decisions, work-item changes and task transitions. Capture actor, organization, IP, user agent and request id. Restrict audit reads to an admin permission. | Audit rows for each event type, request-id correlation, audit read authorization. | Security-relevant actions produce immutable audit records; unauthorized users cannot read them. |
| L01-15 | Security tests | Add end-to-end auth tests: registration, login, refresh rotation, reuse detection, revocation, logout, membership, switching, inactive users, permission denial and cross-tenant attacks. | Full auth flow suite plus frontend route-guard tests. | Security tests cover every Layer 01 feature and run in CI against MySQL. |

### Layer 02 remediation

| ID | Feature | Exact implementation steps | Tests required | Completion criteria |
|---|---|---|---|---|
| L02-01 | Organization | Add organization read/update endpoints and settings integration. Add archive/deactivate rules. Add membership-aware organization listing. | Get/update/archive, unauthorized update, active/inactive behavior. | Organization profile is manageable through the API and settings UI. |
| L02-02 | User | Add user list/get/update/deactivate/invite endpoints. Integrate with auth registration and membership. Add profile UI. | User CRUD, duplicate email, deactivation, cross-tenant access, invitation. | Users can be managed without direct database access. |
| L02-03 | Roles and permissions | Enforce permissions on routes. Add role detail, update, delete and permission assignment/removal. Add role management UI. | Permission matrix, role CRUD, assignment removal, denied access. | Roles and permissions are fully manageable and actually enforced. |
| L02-04 | Departments | Add update/archive/delete endpoints. Add department tree and member assignment UI. Add API tests. | CRUD, parent-child validation, cross-tenant isolation, soft delete. | Departments are fully manageable and visible in the UI. |
| L02-05 | Employees | Add update/terminate/delete endpoints. Add employee detail and org-chart UI. Add API tests. | CRUD, manager/department validation, termination, cross-tenant isolation. | Employees are fully manageable and visible in the UI. |
| L02-06 | Connectors | Add connector create wizard, credential form, connect/disconnect/test actions, CSV upload, run/delivery history and quarantine UI. Restrict management to a connector-admin permission. | UI flows, permission denial, credential redaction, upload, retry/discard. | A tenant admin can configure and operate a connector entirely from the UI. |
| L02-07 | Connected accounts | Add update/delete endpoints and frontend account list. Add tests. | CRUD, duplicate external account, cross-tenant isolation. | Connected accounts are fully manageable and visible. |
| L02-08 | Source events | Add event browser UI and filters. Add update/delete or retention policy. Add conversion tests for all sources. | List/filter, conversion, idempotency, tenant isolation. | Operators can inspect source events and trace them to work items. |
| L02-09 | Work items | Add edit, status transition and delete UI. Add filters and detail view. Add frontend tests for live API. | Update/status/delete UI, cross-tenant access, conflict handling. | Work items are fully operable from the inbox and detail view. |
| L02-10 | Tasks | Add live task list/detail UI, assignment, transition controls and audit events. | Task CRUD UI, valid/invalid transitions, assignment, audit. | Tasks are fully operable from the UI with an audit trail. |
| L02-11 | AI executions | Add execution history UI and connect the LLM provider layer to execution records. Add retry/cancel controls. | Start/complete/cancel, provider failure, cost/token capture, tenant isolation. | AI executions are visible and connected to real provider calls. |
| L02-12 | Approvals | Add approver permission, separation of duties, decision UI, notifications and audit events. Reject self-approval. | Approver-only decision, self-approval rejection, reject path, audit, notification. | Approvals are governed, auditable and actionable from the UI. |
| L02-13 | Conversations | Wire Copilot/Companion to the conversation API. Add conversation list, archive and delete. | Create/list/get, archive, cross-tenant isolation, frontend flow. | Conversations are live in the UI and fully manageable. |
| L02-14 | Messages | Add live message rendering, streaming/polling and edit/delete policy. Add tests. | Append/list, ordering, tenant isolation, frontend send/receive. | Messages are live and ordered in the UI. |
| L02-15 | Documents | Add storage backend, upload/download, update/delete and document UI. Add tests. | Upload, metadata, checksum, access control, delete, cross-tenant isolation. | Documents can be uploaded, retrieved and managed safely. |
| L02-16 | Machines | Add update/delete, detail view and maintenance history. Add API/UI tests. | CRUD, line assignment, cross-tenant isolation. | Machines are fully manageable and visible. |
| L02-17 | Production lines | Add update/delete, line detail and OEE/throughput configuration. Add tests. | CRUD, machine assignment, cross-tenant isolation. | Production lines are fully manageable and visible. |
| L02-18 | Industrial tags | Add update/delete, tag browser and mapping UI. Add tests. | CRUD, machine/line validation, cross-tenant isolation. | Tags are fully manageable and visible. |
| L02-19 | Sensor readings | Add time-range queries, aggregation, retention policy and chart UI. Add tests. | Range query, aggregation, retention, tenant isolation. | Telemetry is queryable and visualized at production scale. |
| L02-20 | Anomalies | Add delete, assignment, acknowledgement workflow, audit and UI. Add update tests. | Create/list/update/delete, acknowledgement, audit, cross-tenant isolation. | Anomalies are fully operable and auditable. |
| L02-21 | Recommendations | Add delete, acceptance workflow, approval linkage and UI. Add update tests. | Create/list/update/delete, acceptance, linkage validation. | Recommendations are actionable and visible. |
| L02-22 | Audit events | Add write-side audit calls for all sensitive actions. Restrict reads to an audit permission. Add audit UI and retention policy. | Event coverage, authorization, request-id correlation, retention. | Audit history is complete, restricted and inspectable. |
| L02-23 | Notifications | Add notification creation from domain events, mark-all-read, dismiss and UI. Add tests. | Create, list, update, mark-all-read, user scoping. | Notifications are generated by real events and fully operable. |
| L02-24 | Knowledge records | Add update/delete, search, embedding pipeline and UI. Add tests. | CRUD, search, tenant isolation, embedding metadata. | Knowledge records are searchable and manageable. |

---

## 3. Layer exit criteria

### Layer 00

- [x] Frontend builds.
- [x] Backend starts.
- [x] MySQL connection works.
- [x] Alembic migrations apply and round-trip.
- [x] Health endpoints work.
- [x] Backend and frontend tests pass.
- [x] Setup documentation exists.

Layer 00 can be treated as complete.

### Layer 01

- [x] Registration, login, refresh rotation, revocation and logout exist.
- [x] Organization membership and switching exist server-side.
- [x] Permissions are enforced, not only stored.
- [x] Tenant identity is checked against a real membership record.
- [x] Frontend routes are protected and sessions restore safely.
- [x] Auth and authorization events are audited.
- [x] End-to-end security tests pass.

Layer 01 is implemented and verified. The previously listed hardening is now
implemented in Layer 05A.

### Layer 02

- [ ] Every entity has complete CRUD or an explicitly documented read-only contract.
- [ ] Every entity has dedicated API tests.
- [ ] Every user-facing entity is wired to the frontend or explicitly marked backend-only.
- [ ] Sensitive mutations enforce permissions and write audit events.
- [ ] Cross-tenant tests exist for every entity.
- [ ] Product UI covers the core workflows: inbox, tasks, approvals, connectors, production and knowledge.

Layer 02 has a strong schema and partial backend implementation, but it is not product-complete.


## Layer 06 ML intelligence update (2026-12-07)

- Implemented the ML engine: data-quality assessment, method eligibility,
  anomaly detection, chronological forecasting, production trend, drift,
  findings, feedback, model registry, artifact checksums and queued training.
- Added migration `e2b3c4d5e6f7`, API routes, permissions, cron task, synthetic
  seed CLI, `/ml` frontend route and typed client.
- Verified 159 backend tests, 31 frontend tests, frontend lint/typecheck/build,
  Ruff, Alembic head, health/readiness and an unauthenticated 401 on ML routes.
- Remaining: labelled anomaly validation, supervised classifier pipeline,
  approval-gated drift retraining and large-fleet training infrastructure.

## Layer 07 Industrial Copilot update (2026-12-07)

- Added `app/copilot` for deterministic intent, evidence retrieval, calculations,
  grounded reasoning, conversations and approval-gated actions.
- Added Copilot tables and migration `f3c4d5e6a7b8`; all records are
  organization-scoped and cross-tenant IDs return `404`.
- Added `copilot.*` permissions, approver visibility of pending actions and the
  `sync-permissions` CLI for existing organizations.
- Added PDF/DOCX text extraction to the document pipeline and Copilot knowledge
  upload/delete endpoints.
- Added Google Gemini as a provider; API keys are sent in `x-goog-api-key`.
- Added `/copilot` frontend workspace, typed API client and tests.
- Verified: 171 backend tests, ruff clean, Alembic drift clean, frontend lint,
  38 Vitest tests and production build.


## Layer 10 AI Companion update (2026-12-16)

- [x] Private per-user companion conversations with search, rename, delete and
  retention expiry.
- [x] Bounded context assembly from assigned work, tasks, knowledge, documents,
  recent conversations, decisions, industrial evidence and investigations.
- [x] Explicit context references for work items, tasks, machines, lines,
  conversations, investigations, documents and knowledge.
- [x] Deterministic authorization and citation filtering before/after the LLM.
- [x] Task, report, workforce, investigation and approval handoffs with audit
  events and separation of duties.
- [x] `/companion` workspace, global slide-over and Production/Inbox/Copilot/
  Workforce entry points.
- [x] Backend and frontend tests, five Playwright browser tests, lint,
  typecheck and production build.
- [ ] Live provider evaluation against a labelled industrial corpus.
- [ ] Vector retrieval for large document and knowledge libraries.

## Layer 11 multi-provider LLM gateway update (2026-12-16)

- [x] Centralized `LLMGateway` used by Industrial Copilot, AI Workforce and AI
  Companion.
- [x] OpenAI, Anthropic Claude and Groq adapters with chat, structured output,
  streaming, usage, model information, timeout, retry and normalized errors.
- [x] Tenant-scoped provider configuration, encrypted keys and key rotation.
- [x] Operation-type routing policies with opt-in fallback and a sensitive
  operation guard.
- [x] Per-attempt usage, latency, token, cost, error and fallback events.
- [x] Circuit breaker, monthly token quota, cancellation and request timeouts.
- [x] `/ai/models`, routing-policy and usage-event APIs; Settings UI for
  provider capabilities, routing policies and recent gateway events.
- [x] Migration `c1d2e3f4a5b6`, focused tests and documentation.
- [ ] Live provider smoke tests with customer-owned keys in staging.
- [ ] Shared Redis-backed rate limiting if multi-region throughput requires it.


## Layer 12 organizational memory update (2026-12-16)

- [x] Tenant-scoped memory records, chunks, versions, feedback and learning
  events with migration `25498d2347d0`.
- [x] Keyword, semantic and hybrid retrieval with citations and verification
  ranking.
- [x] Document, task, investigation, workflow, knowledge and connected-record
  ingestion with content-hash deduplication.
- [x] Append-only feedback and immutable correction versions.
- [x] Copilot evidence, Companion context, AI Workforce tool and retention
  integration.
- [x] `/memory` workspace, typed client and frontend test.
- [ ] Live embedding-provider evaluation against a labelled corpus.
- [ ] Cross-encoder reranking for very large memory stores.

## Layer 13 production intelligence (2026-12-16)

Layer 13 is implemented and verified.

- Backend: production contracts, models, repositories, schemas, service,
  endpoints, permissions, router and `production-alert-evaluate` job.
- Data: `production_targets`, `downtime_events`, `industrial_alerts`,
  `industrial_alert_rules`, `production_reports`; migration `305df85840d1`.
- Frontend: `/production` production intelligence surface and typed API client.
- Tests: `tests/test_production.py`, production API/page unit tests and
  `e2e/production.spec.ts`.
- Docs: `docs/LAYER_13_PRODUCTION_INTELLIGENCE.md`.

Verification: backend 205 passed, frontend 49 passed, Playwright 6 passed,
lint/typecheck/build passed, migration round trip passed.

## Layer 14 Humisense Mini (2026-12-16)

Layer 14 is implemented and verified.

- [x] Compact summary API with open/resolved counts, source availability,
  current employee and notification badge.
- [x] Actionable notification feed for approvals, important work, AI results,
  production alerts and failed AI tasks.
- [x] Server-side inbox source groups and richer poll counts.
- [x] Floating Mini with collapsed/expanded states, responsive layout,
  relevant source filters and capped work list.
- [x] Quick actions for open, assign to me, ask AI, Industrial Copilot,
  approval review and resolve.
- [x] Compact AI companion for ask, summarize, draft and task handoff.
- [x] Per-user, per-organization preferences, configurable shortcut and badge.
- [x] Backend, frontend and Playwright tests; lint, typecheck and build.
- [ ] Mini notification preferences for per-category mute and quiet hours.
- [ ] Optional native desktop notifications if the product needs them.

Verification: backend 208 passed, frontend 53 passed, Playwright 7 passed,
lint/typecheck/build passed, no Layer 14 migration required.

## Layer 15 security, audit and production hardening (2026-12-16)

Layer 15 is implemented and verified.

- [x] Global request-body limit for declared and chunked bodies.
- [x] SSRF-safe pinned transport for connector and LLM outbound requests.
- [x] Tool-argument JSON-schema validation and tenant-scoped user validation.
- [x] Log redaction for URL credentials, bearer tokens and provider keys.
- [x] Audit events for AI completions, connector tests and document downloads.
- [x] Production checks for insecure LLM HTTP and unencrypted SMTP.
- [x] Layer 07 document-download regression fixed.
- [ ] External audit-chain anchoring and log shipping.

## Layer 16 cPanel production deployment (2026-12-17)

Layer 16 is **BLOCKED** against its definition of done. The deployment package
is implemented and locally verified; no cPanel host was available for the real
deployment, restore drill or production smoke test.

- [x] Host compatibility audit script covering Python, Passenger, `a2wsgi`,
  MySQL version/grants/charset, static root, cron, outbound TLS, SSL, resources,
  storage and WebSockets.
- [x] Production environment validator that rejects local hosts, wildcard CORS,
  insecure cookies/HTTP and development database passwords.
- [x] Passenger lifespan adapter and WSGI entrypoint.
- [x] Cross-process MySQL `GET_LOCK` task lock with retry/attempt recording.
- [x] Registered idempotent `sync-permissions` task.
- [x] Full cron schedule and overlap-safe `run_task.sh` wrapper.
- [x] Frontend production build script and SPA/cache `.htaccess`.
- [x] Host-side release, backup, restore and rollback scripts.
- [x] Public and authenticated smoke tests, including work-item CRUD.
- [x] Deployment guide, checklist, security notes and final report.
- [ ] Actual cPanel Python application creation and Passenger startup.
- [ ] Actual cPanel MySQL grants, charset and migration run.
- [ ] AutoSSL/TLS, CORS and cookie verification on real domains.
- [ ] Real cPanel cron execution and log rotation.
- [ ] Real organization switching with a multi-organization account.
- [ ] Real LLM provider call and real Canary connectivity.
- [ ] Real cPanel backup and restore drill.

Verification (local):

```text
Backend: 222 passed
Frontend: 53 passed in 16 files
Playwright: 7 passed
Ruff check passed; Layer 16 files formatted
Frontend lint/typecheck/build: passed
Alembic head: 305df85840d1; drift clean
Local authenticated smoke: 15 pass, 2 skipped (no second org, no billable LLM call)
Cron wrapper: db-check and sync-permissions passed; overlap skip observed
Audit dry run: script executed; correctly reported non-cPanel local host
Actual cPanel deployment: BLOCKED
```

Docs: `docs/LAYER_16_CPANEL_DEPLOYMENT.md`,
`docs/LAYER_16_DEPLOYMENT_REPORT.md`, `docs/DEPLOYMENT_CPANEL.md`.
