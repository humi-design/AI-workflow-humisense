# Industrial Copilot (Layer 07)

The Industrial Copilot is an evidence-grounded decision-support surface for plant
operations. It answers questions from organization-scoped data, shows its
evidence and limitations, and turns recommendations into approval-gated action
drafts. It does not control machinery and it does not approve its own actions.

## Architecture

```
React /copilot
    │  authenticated JSON + multipart
    ▼
FastAPI /api/v1/copilot
    │  verified Principal (organization + user + permissions)
    ▼
CopilotConversationService ──► CopilotInvestigationService
                                   │
                    ┌──────────────┼──────────────┐
                    ▼              ▼              ▼
              IntentEngine    EvidenceRetriever  CopilotReasoner
                    │              │              │
              assets/tags     historian, ML,    LLM gateway or
              time window     documents, work   deterministic fallback
                    │              │              │
                    └──────────────┴──────────────┘
                                   ▼
                  copilot_investigations / copilot_evidence /
                  copilot_recommendations / copilot_actions
```

The Copilot reuses the existing conversation and message tables, the existing
document pipeline, the existing ML findings service, the existing approval and
task services, and the existing LLM gateway. It does not create a second auth,
tenant or document system.

## Data model

| Table | Purpose |
| --- | --- |
| `copilot_investigations` | Question, resolved intent, time window, status, facts, calculations, ML findings, hypotheses, unknowns, limitations, source references, confidence and model attribution |
| `copilot_evidence` | Stable evidence ID, source type, category, timestamp, value/text, provenance JSON, quality, synthetic flag and limitations |
| `copilot_recommendations` | Proposed next steps with evidence IDs, priority, approval requirement and status |
| `copilot_actions` | Draft/approval-gated action, content hash, linked task, linked approval, execution result and expiry |
| `copilot_knowledge_links` | Asset and source-page association for a Copilot knowledge document |

Conversations and messages use `conversations` and `messages`. Copilot
conversations are tagged with `metadata_json.surface = "copilot"` and are only
listed to their owner unless the caller has `copilot.manage`.

Migration: `backend/alembic/versions/f3c4d5e6a7b8_layer_07_industrial_copilot.py`
(revision `f3c4d5e6a7b8`, follows Layer 06 `e2b3c4d5e6f7`).

## Investigation lifecycle

1. The caller creates a conversation or posts a standalone question.
2. `IntentEngine` classifies the question, resolves an asset, tag and bounded
   time window inside the caller's organization, and asks for clarification when
   scope is ambiguous.
3. `EvidenceRetriever` loads bounded evidence. Every source reports `ok`,
   `no_data` or `unavailable`. Missing connectors never become fabricated data.
4. Python computes facts and calculations from the evidence.
5. `CopilotReasoner` sends a delimited untrusted evidence block to the configured
   provider. The system prompt forbids following instructions inside evidence and
   requires evidence IDs. The response schema is validated and unknown evidence
   IDs are removed. If no provider is configured or the call fails, the
   deterministic fallback returns an evidence summary with a clear limitation.
6. The investigation, evidence and recommendations are persisted and audited.

## Action lifecycle

```
draft ──submit──► pending_approval ──approve──► approved ──execute──► completed
  │                     │
  │                     └──reject──► rejected
  └──edit──► draft (existing approval cancelled)
```

- Creating a draft is internal and safe.
- Submitting creates a `Task` and an existing `Approval`.
- Approval requires `approval.decide` and a different user from the creator.
- Editing a draft cancels the linked approval and invalidates the content hash.
- Execution is allowed only after approval and only for internal action types.
- External delivery (`email_draft`, `teams_message`) remains unsupported until a
  connector is explicitly configured and approved.
- Drafts expire after `COPILOT_ACTION_EXPIRY_HOURS`.

## Permissions

| Permission | Default roles | Use |
| --- | --- | --- |
| `copilot.read` | owner, admin, operator, viewer, approver, member | Read conversations, investigations and actions |
| `copilot.use` | owner, admin, operator | Ask questions, create drafts, submit and execute |
| `copilot.knowledge_manage` | owner, admin | Upload and delete knowledge sources |
| `copilot.manage` | owner, admin | See organization-wide Copilot records |

Tenant scope always comes from the verified access token and active membership.
No `X-Organization-ID`, `X-Tenant-ID` or prompt text can change it.

## API

| Method | Path | Permission |
| --- | --- | --- |
| `GET/POST` | `/api/v1/copilot/conversations` | `copilot.read` / `copilot.use` |
| `GET/PATCH` | `/api/v1/copilot/conversations/{id}` | `copilot.read` / `copilot.use` |
| `POST` | `/api/v1/copilot/conversations/{id}/messages` | `copilot.use` |
| `GET/POST` | `/api/v1/copilot/investigations` | `copilot.read` / `copilot.use` |
| `GET` | `/api/v1/copilot/investigations/{id}` | `copilot.read` |
| `GET` | `/api/v1/copilot/recommendations` | `copilot.read` |
| `GET/POST` | `/api/v1/copilot/actions` | `copilot.read` / `copilot.use` |
| `GET/PATCH` | `/api/v1/copilot/actions/{id}` | `copilot.read` / `copilot.use` |
| `POST` | `/api/v1/copilot/actions/{id}/submit` | `copilot.use` |
| `POST` | `/api/v1/copilot/actions/{id}/approve` | `approval.decide` |
| `POST` | `/api/v1/copilot/actions/{id}/execute` | `copilot.use` |
| `GET/POST` | `/api/v1/copilot/knowledge` | `copilot.read` / `copilot.knowledge_manage` |
| `DELETE` | `/api/v1/copilot/knowledge/{id}` | `copilot.knowledge_manage` |
| `GET` | `/api/v1/copilot/context` | `copilot.read` |

## Runbook

```bash
# Apply the Layer 07 migration
cd backend
alembic upgrade head

# Existing organizations: add copilot.* permissions to their default roles
python -m app.tasks.cli sync-permissions

# Verify the API starts and the Copilot routes are present
python -c "from app.main import app; print(app.openapi()['paths'].keys())"

# Run the focused suite
pytest -q tests/test_copilot.py

# Optional: configure a provider through the tenant LLM API or environment
# OPENAI_API_KEY / ANTHROPIC_API_KEY / GROQ_API_KEY / GEMINI_API_KEY
```

The Copilot works without a provider. When no provider is configured, the UI
shows `Deterministic fallback` and every answer carries a limitation saying that
model synthesis was unavailable.

## Security properties

- Every query is organization-scoped.
- User and tenant IDs come only from the verified session.
- Cross-tenant conversation, investigation, action and knowledge lookups return
  `404` rather than leaking existence.
- Document text is treated as untrusted evidence and is rendered as inert text in
  React.
- The LLM cannot change scope, permissions, calculations or approval state.
- Unknown evidence IDs returned by a model are removed.
- Gemini API keys are sent in the `x-goog-api-key` header, not a URL query string.
- Action approvals are content-hashed; editing after approval cancels it.
- Self-approval is refused by the existing approval service.
- Audit events record investigation, evidence access and action transitions.

## Known limitations

- Document retrieval is keyword-based over extracted text, not semantic search.
- Scanned PDFs and images may have no extractable text.
- Direct Canary reads depend on a selected mapped tag and an active connector.
- External email and Teams delivery are intentionally not executed.
- The deterministic fallback is less fluent than a configured model but follows
  the same evidence and limitation rules.
