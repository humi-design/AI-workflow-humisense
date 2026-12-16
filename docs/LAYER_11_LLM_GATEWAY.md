# Layer 11 — Multi-provider LLM gateway

## Purpose

The gateway is the only path from Humisense features to a language model. It
owns tenant provider configuration, routing, fallback, retries, timeouts,
cancellation, usage accounting, cost attribution, circuit breaking and health.

Consumers:

- Industrial Copilot (`operation="copilot_investigation"`)
- AI Workforce agent runs and tools (`operation="agent_run"` / `"agent_tool"`)
- AI Companion (`operation="companion_message"`)
- The public `/ai/complete` route (`operation="api_completion"`)

No feature module imports a vendor SDK or calls a provider HTTP endpoint.

## Provider contract

`app/llm/base.py` defines:

- `LLMRequest` — messages, model override, temperature, output limit, optional
  timeout, response format and JSON schema.
- `LLMResponse` — provider, model, content, token usage, cost, request id,
  finish reason, duration, attempt count and fallback attribution.
- `ModelInfo` — provider name, default model, streaming support, structured
  output support and configured defaults.
- `LLMOperation` — general conversation, industrial investigation, complex
  reasoning, structured extraction, task planning, summarization and report
  generation.
- `LLMErrorCategory` — authentication, rate limit, timeout, network, provider
  unavailable, invalid request, model not found, structured output, invalid
  response, quota, circuit open, cancelled, configuration and unknown.
- `LLMRequestCancelled` — a client cancellation distinct from a provider error.

`LLMProvider` requires `complete` and `health`; `stream` and `model_info` have
defaults. The shared `HTTPProvider` implements bounded retries, `Retry-After`,
timeout and transport error normalization, status-to-category mapping, cost
calculation and JSON-schema validation.

### Adapter capabilities

| Provider | Chat | Structured output | Streaming | Usage | Notes |
| --- | --- | --- | --- | --- | --- |
| OpenAI | yes | JSON schema, strict | SSE | yes | `response_format` |
| Anthropic Claude | yes | JSON schema instruction + validation | SSE | yes | system prompt split |
| Groq | yes | OpenAI-compatible JSON | SSE | yes | OpenAI adapter |
| Gemini | yes | JSON instruction + validation | no | yes | key in `x-goog-api-key` |

Structured responses are validated locally against the requested Draft 2020-12
schema. A provider that returns invalid JSON or a schema mismatch produces the
`structured_output` category; the gateway may then fall back only when policy
allows it.

## Provider configuration

`llm_provider_configs` stores per organization and provider:

- model and optional base URL;
- encrypted API key plus rotation timestamp;
- enabled/default flags;
- allowed model list;
- output-token, temperature and timeout defaults;
- retry policy (`max_retries`, base delay, maximum delay);
- input/output cost per million tokens and monthly token limit;
- health state, last success, consecutive failures and circuit-open time.

API keys use `CredentialCipher`; no read schema returns a key. Rotation uses
`POST /ai/providers/{id}/rotate-key` and only returns `has_api_key` and
`api_key_rotated_at`.

`GET /ai/models` returns configured models and their capability information for
admin screens and diagnostics.

## Routing policies

`llm_routing_policies` is unique on `(organization_id, operation_type)` and
contains a primary provider/model, an optional ordered fallback chain,
`allow_fallback`, `sensitive`, `enabled` and optional output/temperature/timeout
overrides.

Rules:

1. A request resolves its operation type from an explicit type, a known
   operation name or a small alias map (`copilot_investigation` →
   `industrial_investigation`, `agent_run` → `task_planning`, and so on).
2. An enabled policy chooses the primary provider and model.
3. The fallback chain is used only when `allow_fallback` is true and the policy
   is not sensitive.
4. Without a policy, the gateway uses only the organization default provider
   (or the first enabled provider when no default is marked). It never silently
   walks every enabled provider.
5. `industrial_investigation` is sensitive by default. Sensitive policies cannot
   enable automatic fallback, and the API rejects such a policy.
6. A policy or fallback model takes precedence over a request model override.
   The selected model must always be in the provider's allowed model list.
7. Provider, model and fallback references are validated against the caller's
   organization. Cross-tenant IDs are never accepted.

## Reliability

- Transient categories (`rate_limit`, `timeout`, `network`,
  `provider_unavailable`) are retried up to the provider retry policy.
- `429` honors `Retry-After` within a bounded delay.
- Each provider has a circuit breaker. Consecutive failures open the circuit for
  the configured cooldown; requests skip it and may use an allowed fallback.
- Request timeouts are enforced by the adapter and by the gateway's overall
  guard. Cancellation checks run before calls and while streaming.
- Monthly token limits are checked from `llm_usage_events` before a call.
- Structured output is validated before a response is accepted.
- Provider errors are normalized and never include prompt text, response text
  or credentials.

## Usage and observability

Every attempted provider records an `llm_usage_events` row with:

- organization, provider config, provider and model;
- operation and request type;
- authenticated user and request id when available;
- prompt, completion and total tokens;
- cost in micros;
- status, error code and error category;
- duration, attempt count;
- fallback source, reason and provider-changed flag.

`GET /ai/usage` groups requests by provider/model with token, cost, success,
failure and average duration aggregates. `GET /ai/usage/events` returns recent
attempts without prompts. The Settings AI panel shows both.

Prometheus metrics:

- `humisense_llm_requests_total{provider,result}`
- `humisense_llm_tokens_total{provider,direction}`
- `humisense_llm_request_duration_seconds{provider}`

Fallback transitions also emit a structured warning log with organization,
provider, previous provider and request type. Health checks update the provider
row from the `provider-health` cron task or an admin test.

## Configuration

New settings in `app/core/config.py`:

| Setting | Default | Purpose |
| --- | --- | --- |
| `LLM_TIMEOUT_SECONDS` | 60 | Default request timeout |
| `LLM_MAX_OUTPUT_TOKENS` | 1024 | Default output limit |
| `LLM_TEMPERATURE` | 0.2 | Default sampling temperature |
| `LLM_MAX_RETRIES` | 2 | Retry count for transient failures |
| `LLM_RETRY_BASE_DELAY_SECONDS` | 0.5 | Initial retry delay |
| `LLM_RETRY_MAX_DELAY_SECONDS` | 5 | Maximum retry delay |
| `LLM_CIRCUIT_FAILURE_THRESHOLD` | 3 | Failures before opening a circuit |
| `LLM_CIRCUIT_COOLDOWN_SECONDS` | 60 | Circuit-open duration |

Per-provider retry policy overrides the retry settings; per-provider and
per-policy output/temperature/timeout values override the request defaults.

## API

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/ai/models` | Configured models and capabilities |
| `GET /api/v1/ai/providers` | List provider configuration without keys |
| `POST /api/v1/ai/providers` | Create a provider |
| `PATCH /api/v1/ai/providers/{id}` | Update configuration |
| `POST /api/v1/ai/providers/{id}/rotate-key` | Rotate the encrypted key |
| `POST /api/v1/ai/providers/{id}/test` | Run a health check |
| `DELETE /api/v1/ai/providers/{id}` | Delete a provider |
| `GET /api/v1/ai/routing-policies` | List operation policies |
| `POST /api/v1/ai/routing-policies` | Create a policy |
| `PATCH /api/v1/ai/routing-policies/{id}` | Update a policy |
| `DELETE /api/v1/ai/routing-policies/{id}` | Delete a policy |
| `GET /api/v1/ai/usage` | Aggregated usage and cost |
| `GET /api/v1/ai/usage/events` | Recent attempts and fallback events |
| `POST /api/v1/ai/complete` | Provider-independent completion |

Provider and policy management require `ai.manage`; reads require `ai.read`.
All queries derive the organization from the verified principal.

## Frontend

`src/components/settings/ai-panel.tsx` supports provider create/edit/delete,
default selection, allowed models, output/temperature/timeout defaults, retry
policy, monthly token limits, input/output cost, key rotation, health tests,
capabilities, routing policies, usage and recent gateway events.
`src/lib/api/ai.ts` is the typed client. The UI renders empty states and never
fabricates provider data.

## Tests

`tests/test_llm_gateway.py` uses mock providers and `httpx.MockTransport` only:

- provider configuration, update, cost/limit fields, model information and key
  rotation;
- routing-policy CRUD, duplicate, model-allow-list and sensitive validation;
- configured fallback attribution and usage events;
- no silent fallback without a policy;
- sensitive operations never falling back;
- cancellation, timeout, circuit breaker and `429` retry;
- structured-output rejection.

`tests/test_llm.py` covers default provider selection, each adapter, missing
keys and Gemini's header-only key handling.

Verification at completion:

```text
Backend: 197 passed
Frontend: 42 passed in 12 files
Playwright: 5 passed
Frontend build/typecheck: passed
Ruff check/format: passed
Alembic head: c1d2e3f4a5b6; alembic check clean
```
