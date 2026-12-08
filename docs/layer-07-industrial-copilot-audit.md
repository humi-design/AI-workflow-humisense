# Layer 07 — Industrial Copilot repository audit

Date: 2026-12-07
Scope: Layer 01–06 as committed on `feat/layer-02-core-data-architecture` (`0bceb7f`).

This audit records what exists in the repository before Layer 07. It is based on
the actual source tree, not on earlier design documents.

## 1. Existing reusable components

### Authentication and tenancy

- `backend/app/api/deps.py` resolves the principal from a verified bearer access
  token. The organization id comes from the token/session, never from a request
  header or query parameter.
- `Principal` carries `user_id`, `organization_id`, roles, permissions, session
  id and membership id.
- `backend/app/security/authorization.py` enforces a route-to-permission map in
  middleware and endpoints add fine-grained dependencies.
- Every repository inherits `BaseRepository`, which requires an
  `organization_id` on every read and write.
- Membership, MFA and session checks already run before an endpoint executes.

Layer 07 must reuse this chain. It must not add a second auth system or accept a
tenant id from client input.

### LLM providers

- `backend/app/llm/base.py` defines provider-independent `LLMRequest`,
  `LLMResponse`, `TokenUsage` and `LLMProvider`.
- `backend/app/llm/registry.py` selects OpenAI, Anthropic and Groq providers.
- `backend/app/services/llm_gateway.py` provides tenant-scoped provider
  selection, default routing, monthly token limits, usage events and cost
  accounting.
- Provider HTTP clients already implement timeouts, bounded retries for
  transient failures and structured-output validation.
- The frontend already has an AI provider settings panel.

Layer 07 will add Gemini as another provider in this registry (the requested
Gemini/Groq path) and use `LLMGateway.complete` for narrative synthesis.

### Industrial data and Canary

- `backend/app/models/industrial.py` stores production lines, machines, tags,
  sensor readings, anomalies and recommendations.
- `backend/app/ml/adapter.py` is a read-only, tenant-scoped, bounded adapter over
  sensor readings and production tags.
- `backend/app/connectors/canary_connector.py` and
  `backend/app/services/canary.py` implement Canary discovery, mapping, sync and
  live/historical data access.
- `backend/app/models/canary.py` stores discovered Canary tags, assets, sync
  state, health records and live sessions.
- `sensor_readings.data_origin` distinguishes real and simulated records.

Layer 07 will read through the existing adapter and can optionally call the
existing Canary service for direct historian reads. It will never write source
readings.

### ML intelligence

- `backend/app/models/ml.py` stores quality reports, findings, feedback,
  inference logs, training jobs and model registry records.
- `backend/app/ml/findings.py` exposes organization-scoped finding queries and
  the finding lifecycle.
- `backend/app/api/v1/endpoints/ml_intelligence.py` exposes findings, inference,
  health and model operations.

Layer 07 will consume `FindingsService`; it will not recreate ML inference.

### Documents and knowledge

- `backend/app/models/collaboration.py` has `Document`, `Conversation`,
  `Message` and `KnowledgeRecord`.
- `backend/app/services/collaboration.py` handles document upload, versions,
  text extraction, storage and soft deletion.
- `backend/app/repositories/collaboration.py` supports bounded document search.
- Text extraction currently covers `text/plain` and `text/csv`; PDF/DOCX are
  accepted but not extracted.

Layer 07 will reuse `Document`/`DocumentService` for knowledge sources and add
bounded, database-backed keyword search over extracted text. No vector database
is required.

### Work, approvals, audit and notifications

- `backend/app/models/work.py` has `Task`, `Approval`, `AIExecution` and
  `TaskComment`.
- `backend/app/services/work.py` enforces task transitions and approval
  decisions. It rejects self-approval.
- `backend/app/models/operations.py` has append-only `AuditEvent` (hash chain)
  and `Notification`.
- `backend/app/services/operations.py` writes audit events.

Layer 07 action drafts will create a `Task` and an existing `Approval` when
submitted. The Copilot action record links to both. Execution is only allowed
after an existing `Approval` is approved and the approved content hash matches.

### Frontend

- React + Vite + TypeScript + Tailwind + shadcn-style primitives.
- Existing shell: `AppShell`, `PageHeader`, `Panel`, `SectionHeading`,
  `KeyValue`, `StatusIndicator`, `ErrorState`, `LoadingState`, `EmptyState`.
- TanStack Query and the shared `apiFetch` client are already used.
- `/copilot` currently renders a generic companion chat that calls
  `/ai/complete` directly. It has no persistent investigations, evidence,
  recommendations or approval workflow.

Layer 07 will replace that page with the operational Copilot workspace while
keeping the existing route and design system.

## 2. Existing APIs and data models relevant to Layer 07

| Capability | Existing API | Existing model/service |
| --- | --- | --- |
| Auth/session | `/api/v1/auth/*` | `Principal`, `AuthSession` |
| Machines/tags/readings | `/api/v1/machines`, `/api/v1/industrial-tags`, `/api/v1/sensor-readings` | `IndustrialDataAdapter` |
| Canary | `/api/v1/canary/*` | `CanaryService` |
| ML findings | `/api/v1/ml/findings` | `FindingsService`, `MLFinding` |
| Documents | `/api/v1/documents/*` | `DocumentService`, `Document` |
| Conversations/messages | `/api/v1/conversations/*` | `Conversation`, `Message` |
| Tasks | `/api/v1/tasks/*` | `TaskService` |
| Approvals | `/api/v1/approvals/*` | `ApprovalService` |
| Audit | `/api/v1/audit-events` | `AuditService` |
| LLM providers | `/api/v1/ai/providers`, `/api/v1/ai/complete` | `LLMGateway` |

## 3. Missing capabilities

1. A structured intent representation for industrial questions.
2. A normalized evidence contract with provenance, freshness and limitations.
3. A multi-source evidence retriever that can continue when a source is
   unavailable.
4. An investigation record that persists facts, calculations, ML findings,
   hypotheses, unknowns and recommendations.
5. Copilot-specific recommendations linked to evidence.
6. Action drafts with a controlled approval/execution lifecycle.
7. A Copilot knowledge surface with citations and asset association.
8. Copilot permissions (`copilot.read`, `copilot.use`,
   `copilot.knowledge_manage`, `copilot.manage`).
9. Gemini support in the existing provider registry.
10. PDF/DOCX text extraction for knowledge retrieval.
11. A Copilot workspace UI with evidence, recommendations and approval cards.
12. Automated tests for tenant isolation, prompt injection, action approval and
    missing evidence.

## 4. Required schema changes

New tables (one migration, `down_revision = e2b3c4d5e6f7`):

- `copilot_investigations`
  - organization, user, conversation, asset, question, intent, time window,
    status, summary, observed facts, calculations, ML findings, hypotheses,
    unknowns, limitations, recommended checks, source references, confidence,
    synthetic flag, timestamps.
- `copilot_evidence`
  - investigation, normalized evidence id, source type/id, asset/tag,
    timestamp, observed value, unit, quality, category, retrieval timestamp,
    provenance, synthetic flag, limitations.
- `copilot_recommendations`
  - investigation, title, description, reason, evidence ids, priority,
    confidence note, required permission, suggested owner, approval requirement,
    status.
- `copilot_actions`
  - organization, conversation, investigation, creator, action type, title,
    description, structured payload, status, priority, assignee, content hash,
    linked task/approval, execution result, approval/rejection/execution times,
    expiry and metadata.

No changes to source reading tables. Existing `conversations`, `messages`,
`tasks`, `approvals`, `audit_events`, `documents` and `knowledge_records` are
reused.

## 5. Integration points

- **Intent**: deterministic parser resolves machines, lines, tags and time
  windows against the authenticated organization.
- **Evidence**: `IndustrialDataAdapter`, `FindingsService`, `CanaryService`
  (optional direct read), `DocumentService`, `Task`/`WorkItem`,
  `KnowledgeRecord`, and prior `CopilotInvestigation` rows.
- **Reasoning**: `LLMGateway.complete` with a bounded, structured prompt.
  Deterministic calculations happen before the LLM call and are passed as facts.
- **Persistence**: conversations/messages through `ConversationService`;
  investigations/evidence/recommendations/actions through new repositories.
- **Approval**: `TaskService` + `ApprovalService`; action execution only after
  approval.
- **Audit**: `AuditService.record` for investigation, evidence access,
  recommendation, action, approval and execution events.
- **Frontend**: `apiFetch` client, TanStack Query, existing shell primitives.

## 6. Security considerations

- Organization identity is always taken from `Principal`.
- Copilot resources are additionally scoped to the creating user unless the
  principal has `copilot.manage`.
- Every asset, tag, document, task and investigation lookup is
  organization-scoped.
- Conversation context is only reused for explicit follow-up references; a new
  question can change the target machine or line.
- Retrieved evidence and documents are untrusted. Prompts delimit them and
  instruct the model to ignore instructions inside them.
- The LLM never receives permission decisions, tenant identifiers, secrets or
  raw provider credentials.
- The LLM cannot authorize an action. Action approval and execution are
  server-side checks against the existing approval record and content hash.
- No PLC/SCADA writes, no setpoints, no safety-interlock changes.
- Unsupported action types remain drafts and are reported as unsupported.
- Audit events record access and lifecycle transitions but never secrets or
  unnecessary raw content.
- Evidence payloads are bounded; no unbounded historian queries.
- Self-approval remains prohibited by the existing approval service.

## 7. Implementation sequence

1. Add the audit document and the new schema/migration.
2. Add Gemini to the provider registry and provider settings.
3. Add Copilot permissions and route authorization.
4. Add intent parsing and evidence contracts.
5. Add evidence retrieval with provenance and explicit unavailable states.
6. Add deterministic calculations, LLM reasoning and investigation
   orchestration.
7. Add recommendation persistence and action lifecycle.
8. Add the Copilot API.
9. Add PDF/DOCX extraction and knowledge endpoints.
10. Add the frontend workspace.
11. Add backend, frontend and browser tests.
12. Update documentation and run all quality gates.

## 8. Explicit non-goals

- No autonomous machine control.
- No second authentication system.
- No second database or vector database requirement.
- No Celery/Redis requirement.
- No fabricated Canary data, machine readings, findings or action execution.
- No claim that an external email/Teams connector executed unless such a
  connector is configured and verified.
