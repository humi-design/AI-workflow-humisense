# Layer 15 — Security, audit and production hardening

Date: 2026-12-16

Scope: the complete repository at Layer 14, including the FastAPI service, the
React console, migrations, background tasks and deployment configuration.

## Outcome

Layer 15 is a hardening pass, not a feature layer. The application keeps the
same tenant, permission, approval and evidence contracts. This pass closes
request-boundary, outbound-network, tool-input, logging and audit gaps, and adds
focused regression tests.

Validation:

| Check | Result |
| --- | --- |
| `backend/.venv/bin/ruff check .` | pass |
| `backend/.venv/bin/python -m pytest` | 219 passed |
| `frontend npm test` | 53 passed |
| `frontend npm run build` | pass (`tsc -b` + Vite) |
| `frontend npx playwright test` | 7 passed |
| `pip-audit -r requirements.txt` | no known vulnerabilities |
| `npm audit --omit=dev` | 0 vulnerabilities |

## Findings and fixes

### 1. Outbound LLM requests could reach internal services

Severity: high.

Tenant administrators can configure a provider base URL. A URL such as
`https://127.0.0.1:8000` or a DNS name that resolves to a private address could
make the backend call an internal service (SSRF). Redirects could also move the
request after validation.

Fix:

- `app/connectors/transport.py` adds `PinnedHTTPTransport`. It resolves the
  host, validates every resolved address against private, loopback,
  link-local and metadata ranges, then connects to the validated IP while
  keeping the original hostname for the `Host` header and TLS SNI/certificate
  verification.
- Redirects are not followed by the transport. A connector must validate and
  follow a redirect explicitly.
- `app/services/llm_gateway.py` uses the pinned transport for provider calls
  and validates create/update/test paths.
- Provider URLs require HTTPS unless `LLM_ALLOW_INSECURE_HTTP=true`.
  `LLM_ALLOW_PRIVATE_NETWORKS` remains an explicit opt-in and should stay
  false on public deployments.
- `LLM_ALLOW_INSECURE_HTTP` is rejected in production.

### 2. Request bodies were limited per endpoint, not at the edge

Severity: high.

JSON, form and chunked bodies could be buffered before an endpoint rejected
them. FastAPI converts exceptions raised from a request stream into a generic
`400`, so a limit raised inside the stream could not produce a correct `413`.

Fix: `app/core/body_limit.py` adds `RequestBodyLimitMiddleware`:

- rejects an invalid `Content-Length`;
- rejects a declared length above `MAX_REQUEST_BYTES` with `413`;
- buffers chunked requests up to the limit, then replays the body to the router;
- returns `413` before the router can parse an oversized chunked body;
- leaves `GET`, `HEAD` and `OPTIONS` untouched so streaming responses keep
  their normal disconnect listener.

`MAX_REQUEST_BYTES` must be at least `DOCUMENT_MAX_BYTES`; `.env.example`
documents the setting. Per-endpoint limits remain in place for CSV, webhook and
document uploads.

### 3. Logs could retain credentials and bearer tokens

Severity: medium.

Exception text and structured log fields could contain URLs with embedded
credentials, bearer tokens or provider keys.

Fix: `app/core/logging.py` adds `redact_text()` and secret patterns for URL
credentials, `Bearer` tokens and `sk-`/`rk-`/`pk-` keys. The JSON formatter and
exception formatter apply it. Request ids default to `-` instead of an empty
value.

### 4. Tool arguments were not validated against their declared schema

Severity: high.

An agent could dispatch a tool with missing, mistyped or oversized arguments.
Tool schemas existed but were documentation, not an execution gate.

Fix:

- `app/workforce/registry.py` validates arguments with
  `Draft202012Validator` before dispatch. Invalid input raises a structured
  `BadRequestError`; schema errors fail closed.
- `app/workforce/tools.py` calls `validate_tool_arguments()` before every
  dispatch.
- `app/services/agents.py` enforces the permanent deny-list, the agent's denied
  tools and allowed tools before argument validation.
- Tool input schemas now declare typed properties, required fields and minimum
  lengths for identifiers.

### 5. Cross-tenant user lookup in validation

Severity: high.

`ValidationService` could resolve a user id without constraining it to the
caller's organization. A guessed id could confirm the existence of another
tenant's user.

Fix: `UserRepository.get_for_member(organization_id, user_id)` resolves a user
only through an active membership in that organization. The validation service
uses it for every referenced user.

### 6. Companion context references were too permissive

Severity: medium.

Companion callers can pass structured context references. Unvalidated types,
empty ids or large lists could broaden retrieval or create noisy prompts.

Fix: `app/companion/context.py` accepts only known reference types, rejects
empty ids, caps references at ten and resolves the employee profile inside the
tenant scope.

### 7. Audit coverage gaps

Severity: medium.

Several sensitive actions were not recorded:

- LLM completions (`/ai/complete`);
- connector connection tests;
- document downloads.

Fix: these paths now write `AuditService` events with the request id, actor,
tenant and bounded metadata. A regression assertion checks the document
download event in `tests/test_05f_completion.py`.

### 8. LLM JSON-schema input was unbounded

Severity: medium.

Callers could submit a very large or deeply nested JSON schema for structured
output, increasing parsing and validation cost.

Fix: `app/schemas/ai_platform.py` bounds the serialized schema size and
validates its shape before the request reaches the provider.

### 9. Production configuration gaps

Severity: medium.

- `LLM_ALLOW_INSECURE_HTTP` must be false in production.
- SMTP delivery must use TLS or SSL in production.
- The production policy still requires an explicit secret, non-local hosts,
  secure cookies, explicit CORS origins and a non-placeholder database
  password.

### 10. Layer 07 Copilot and collaboration regression

Severity: high (functional).

The document download route read `Document.current_version`, which does not
exist on the model, and returned `500` for a valid document. The audit event
added in this pass exposed the bug. The route now reads the stored metadata
version and returns the file. Layer 07 Copilot and LLM gateway tests pass with
the new pinned transport.

## Files changed

| Area | Files |
| --- | --- |
| Request boundary | `app/core/body_limit.py`, `app/application.py`, `.env.example` |
| Outbound network | `app/connectors/transport.py`, `app/services/llm_gateway.py` |
| Tool execution | `app/workforce/registry.py`, `app/workforce/tools.py`, `app/services/agents.py` |
| Tenant validation | `app/repositories/user.py`, `app/services/validation.py` |
| Companion context | `app/companion/context.py` |
| Logging | `app/core/logging.py` |
| Audit | `api/v1/endpoints/{ai,collaboration,connectors}.py` |
| Schemas | `app/schemas/ai_platform.py` |
| Configuration | `app/core/config.py`, `.env.example` |
| Tests | `tests/test_layer15_hardening.py`, `tests/test_05f_completion.py` |

## Residual risks

These are tracked, not silently accepted:

- `/metrics` returns `404` in production when `METRICS_TOKEN` is empty. Set a
  token if an external scraper must reach it.
- Chunked request bodies up to `MAX_REQUEST_BYTES` are buffered in memory. The
  limit bounds the exposure; a reverse proxy should enforce the same limit.
- The audit hash chain is locally anchored. An operator with direct database
  access can rewrite the chain; publish periodic chain heads to append-only
  storage for stronger evidence.
- Prompt injection is mitigated by delimiters, evidence-id filtering and
  deterministic fact computation, but not eliminated. Treat model output as
  advisory.
- LLM provider contracts are fixture-tested. Run a smoke test with a
  tenant-owned key before relying on a new provider in production.
- No load test at projected production concurrency has been run.
- No external log shipping, alerting or synthetic connector monitoring is
  configured in this repository.

## Verification commands

```bash
cd backend
.venv/bin/ruff check .
.venv/bin/python -m pytest

cd ../frontend
npm test
npm run build
npx playwright test
```

`npx playwright test` requires the local `humisense` schema to be migrated and
Chromium installed (`npx playwright install chromium`).
