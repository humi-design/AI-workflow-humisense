# Master Milestone Audit — 05A–05E

Audit date: 2026-12-07
Repository: `AI-workflow-humisense`
Branch: `feat/layer-02-core-data-architecture`
Rule: a capability is **COMPLETE** only when the implementation exists and was
verified with executed tests, migrations or a live runtime check. Files alone
are not evidence.

## Baseline execution

| Check | Result |
|---|---|
| Docker / MySQL | Docker daemon started; `mysql:8.4` container healthy on `127.0.0.1:3306` |
| Backend lint | `ruff check .` passed |
| Backend tests | **115 passed**, 1 Starlette `httpx` deprecation warning |
| Frontend tests | **27 passed** in 6 files |
| Frontend typecheck | Passed |
| Frontend production build | Passed |
| Alembic head | `a1b2c3d4e5f6` |
| Migration round trip | `a1b2c3d4e5f6 → base → a1b2c3d4e5f6` passed on MySQL 8 |
| npm audit | 0 vulnerabilities |
| pip-audit | No known vulnerabilities |
| Runtime smoke | `health/live`, `health/ready` and `meta` returned `200` |

The baseline is healthy. The repository is not an empty scaffold: Layers 00,
01, 02, 04, 05A and 05B are substantially implemented. The remaining gaps are
concentrated in domain breadth, connector depth, frontend workflow coverage and
release engineering.

## Audit matrix

| Workstream | Capability | Current state | Evidence | Risk | Action |
|---|---|---|---|---|---|
| 05A | Registration, login, logout, refresh rotation, reuse detection, revocation | COMPLETE | `backend/app/services/auth.py`, `backend/tests/test_auth.py`; 27 auth/security tests passed | Low | Preserve; add invalid-issuer/algorithm and token-reuse coverage |
| 05A | Session-bound access tokens, active user/membership/organization checks | COMPLETE | `app/security/authorization.py`, `get_principal`, `test_auth.py` inactive-user and cross-tenant tests | Low | Preserve |
| 05A | Permission-based authorization and role-escalation guards | COMPLETE | Central `required_permission` map; `test_admin_cannot_escalate_to_owner_or_manage_owner` | Low | Preserve |
| 05A | TOTP MFA, recovery codes, organization MFA policy | COMPLETE | `services/mfa.py`, `test_mfa_enrollment_challenge_and_one_time_replay`, new recovery-code reuse test | Low | Preserve |
| 05A | WebAuthn passkeys and step-up authentication | COMPLETE | `services/passkeys.py`, `/auth/passkeys/*`, `/auth/step-up`, `test_passkey_registration_options_require_password` | Medium | Add a browser WebAuthn assertion test in a real browser |
| 05A | Transactional email outbox, SMTP adapter, retry, delivery logs | COMPLETE | `services/email.py`, `email-outbox` task, `test_email_dispatcher_delivers_and_clears_context` | Medium | Live SMTP delivery is BLOCKED without provider credentials |
| 05A | Rate limiting, lockout, security events | COMPLETE | `rate_limit_buckets`, `RateLimiter`, `security_events`; auth tests | Low | Preserve |
| 05A | Multi-tab refresh coordination | PARTIAL | Refresh rotation is server-safe and row-locked; frontend coordinates bootstrap; cross-tab logout now uses `BroadcastChannel`; no cross-tab access-token handoff | Medium | Document single-active-refresh-tab limitation; do not broadcast tokens |
| 05A | Password-reset and invitation token single-use | COMPLETE | Hashed tokens, status checks, new replay assertions in `test_auth.py` | Low | Preserve |
| 05B | Existing core tables and tenant-scoped repositories | COMPLETE | 44 tables; `test_core_tables_are_registered`; cross-tenant repository tests | Low | Preserve |
| 05B | Sites/plants, task comments/history, document versions, agent/workflow definitions, memory records, industrial status/events, application/integration events | MISSING | No models or migrations for these entities | High | Add only as required by the next product slice; do not invent unused tables |
| 05B | CRUD APIs for work items, tasks, approvals, industrial assets, connectors, people | COMPLETE | `app/api/v1/endpoints/*`, `test_api_work.py`, `test_core_data.py` | Low | Preserve |
| 05B | CRUD APIs for departments, employees, documents, knowledge, organizations | PARTIAL | Backend routes exist for several; frontend management surfaces are incomplete | Medium | Complete UI and missing lifecycle routes |
| 05B | Tenant isolation across direct object access, search, writes and related resources | COMPLETE for implemented resources | Repository scoping, `ensure_organization_access`, cross-tenant API tests | Low | Extend tests to each new entity |
| 05B | Data retention, soft deletion, audit retention, sensor retention | PARTIAL | Soft deletes and audit tables exist; retention policy is not automated | Medium | Add documented retention jobs and tests |
| 05B | Time-series query indexes and bounded sensor history | PARTIAL | Tenant/time indexes and bounded API limits exist; no aggregate endpoint | Medium | Add aggregation and retention policy |
| 05C | Authentication UI, protected routes, session restoration | COMPLETE | `AuthProvider`, `RequireAuth`, login/register/reset/verify/MFA pages; frontend tests | Low | Preserve |
| 05C | Organization, member, role and invitation management | COMPLETE | Members/security settings panels and backend routes | Low | Preserve |
| 05C | Department and employee management UI | MISSING | Backend models/routes exist; no department/employee screens | Medium | Build management screens |
| 05C | Unified Inbox work items and approvals | COMPLETE for create/decide | `src/pages/inbox.tsx`, `useCreateWorkItem`, `useDecideApproval`; create and approval now call the API and invalidate queries | Low | Add filters for “assigned to me” and “needs attention” backed by API parameters |
| 05C | Task management UI | PARTIAL | Backend task lifecycle complete; Inbox shows work items, not a task board | Medium | Add task list/detail, assignment, status and comments |
| 05C | Connector management UI | PARTIAL | Settings lists connectors and marks demo fallback; no create/test/sync/quarantine screens | High | Build connector catalogue, credential form, test/sync/history/quarantine UI |
| 05C | Documents and knowledge UI | MISSING | Backend models/routes exist; no upload, version, search or attribution UI | High | Build document and knowledge surfaces |
| 05C | Industrial interface | PARTIAL | Production page reads live lines/machines/anomalies with explicit demo fallback; utilization is labeled demo | Medium | Add tag/reading browser, freshness/quality labels and bounded history |
| 05C | Loading, error, empty states, accessibility, code splitting | COMPLETE | Shared shell states, route-level lazy pages, keyboard-accessible controls | Low | Preserve |
| 05D | CSV ingestion and signed webhook ingestion | COMPLETE | `csv_connector.py`, `webhook_connector.py`, `test_connectors.py` | Low | Preserve |
| 05D | Connector interface, registry, idempotency, retry, quarantine | COMPLETE | `app/connectors/base.py`, `services/ingestion.py`, connector tests | Low | Preserve |
| 05D | REST, email, Teams, Slack, WhatsApp, ERP, CRM, OPC-UA, MQTT adapters | MISSING / PREPARED | `app/connectors/prepared.py` exposes configuration only; all raise `NotImplementedFeatureError` | High | Implement one adapter at a time with real vendor contracts and tests |
| 05D | Canary Labs historian adapter | PARTIAL | Prepared config only; no authentication, tag browse or tag data retrieval | High | Implement against the documented Canary Read API; live hardware verification BLOCKED |
| 05D | Credential encryption and key rotation | PARTIAL | Fernet-style `SensitiveDataCipher` with environment key; no versioned key rotation | Medium | Add key-version metadata and rotation runbook |
| 05D | Cron-compatible job processing, locking and bounded batches | COMPLETE | `app/tasks/*`, `test_tasks.py`, email/connector retry tasks | Low | Preserve |
| 05E | Backend/frontend tests, typecheck, lint, build | COMPLETE | Baseline above plus new security tests | Low | Keep CI required |
| 05E | CI with MySQL, migrations, tests, audits and secret scan | PARTIAL → IMPLEMENTED | `.github/workflows/ci.yml` extended with typecheck, migration round trip, dependency audit and TruffleHog | Medium | Confirm the workflow runs on the remote repository |
| 05E | Security testing: invalid JWT, issuer, algorithm, token reuse, IDOR, cross-tenant | PARTIAL → IMPROVED | Added invalid issuer/algorithm, reset reuse, invitation reuse, MFA recovery reuse and self-approval tests | Medium | Add webhook replay and concurrent-refresh tests |
| 05E | Observability: structured logs, request IDs, health/readiness | COMPLETE | `core/logging.py`, middleware, health tests | Low | Preserve |
| 05E | cPanel deployment, backup/restore, rollback | PARTIAL | Layer 16 adds audit, Passenger adapter, cron runner, backup/restore/rollback scripts and smoke tests; no real cPanel deployment or restore drill | High | Execute `docs/LAYER_16_CPANEL_DEPLOYMENT.md` on a real host and record section 12 |
| 05E | Frontend lint | MISSING | No ESLint configuration; typecheck is the current static gate | Low | Add ESLint when frontend rules are agreed |

## Changes made during this audit

- Prevented a requester from deciding their own approval.
- Added security tests for invalid issuer, wrong algorithm, password-reset reuse,
  invitation reuse and MFA recovery-code reuse.
- Removed the frontend’s local-only work-item fallback and wired approval
  decisions to the API with query invalidation.
- Added cross-tab logout coordination without broadcasting tokens.
- Extended CI with frontend typecheck, migration round trip, dependency audits
  and secret scanning.
- Added the documentation set listed in `docs/KNOWN_LIMITATIONS.md`.

## Verification snapshot after changes

| Check | Result |
|---|---|
| Backend tests | **120 passed** (115 baseline + 5 new tests; reuse assertions extend existing tests) |
| Frontend tests | **27 passed** |
| Frontend typecheck | Passed |
| Frontend build | Passed |
| Alembic head | `a1b2c3d4e5f6` |
| Migration round trip | `a1b2c3d4e5f6 → base → a1b2c3d4e5f6` passed on MySQL 8 |
| npm audit | 0 vulnerabilities |
| pip-audit | No known vulnerabilities |
| Runtime smoke | `health/live`, `health/ready` and `meta` returned `200` |
| CI workflow | Present; remote execution not verified in this environment |

## Release verdict

**CONTROLLED PILOT READY** for the implemented authentication, tenancy,
work-item and approval slice. The platform is **not** production verified:
Canary and the other enterprise connectors are not operational, several
management surfaces are missing, and no real cPanel deployment or restore drill (Layer 16 is packaged but BLOCKED on host access)
has been performed.
