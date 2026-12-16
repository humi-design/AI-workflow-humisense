# Layer 10 — Humisense AI Companion

The AI Companion is a private, per-user productivity assistant. It reuses the
existing conversation, task, approval, Copilot, workforce, LLM and collaboration
interfaces. It does not add a second authorization system.

## Boundary

- Conversations are `conversations` rows with `metadata_json.surface =
  "companion"`. Messages are ordinary `messages` rows.
- A companion conversation is visible only to its creator inside the tenant.
  Cross-tenant IDs and another employee's conversation return `404`.
- The generic collaboration API hides the `companion` surface: it is omitted
  from `GET /conversations`, and generic detail/message routes return `404`.
  `POST /conversations` rejects `metadata_json.surface = "companion"`; only the
  companion service can create that surface.
- Route authorization uses the central route map: `GET /companion/*` requires
  `copilot.read`; mutations require `copilot.use`. Individual context sources
  additionally require `work.read`, `industrial.read`, `copilot.read` or
  `copilot.manage`.
- The LLM never decides authorization. Python resolves the employee profile,
  authorized sources, permissions and bounded excerpts before any provider call.
- Missing sources produce `no_data` / `unavailable` sections and warnings. They
  are never replaced with invented readings.

## Context assembly

`CompanionContextAssembler` runs in this order:

1. Validate at most ten explicit context references.
2. Resolve the caller's user and employee profile.
3. Resolve explicit references: work item, task, machine, production line,
   conversation, investigation, document or knowledge record.
4. If `work.read` is present, add the caller's assigned open tasks and work
   items, matching knowledge and documents, recent companion/Copilot
   conversations and approvals the caller requested or decided.
5. If `industrial.read` is present, add bounded evidence from the existing
   Copilot evidence retriever for matching machines or lines.
6. If `copilot.read` is present, add the caller's recent investigations.
7. Deduplicate by `(source_type, source_id)`, cap items, cap each excerpt and
   cap the total prompt characters. Every retained item receives a `[Cn]`
   citation id.

The system prompt treats every excerpt as untrusted data, requires bracketed
citations, forbids claiming execution and states that consequential actions
need human approval. Output citation ids are filtered against the retrieved
set; unknown ids become `[unverified source]`. If no provider is configured or
the provider fails, a deterministic fallback answer is stored instead.

## Persistence, search and retention

- `POST /api/v1/companion/conversations` creates a thread.
- `GET /api/v1/companion/conversations?query=...` searches only the caller's
  companion conversations and excludes expired threads.
- `GET /api/v1/companion/conversations/{id}` returns messages, citations,
  context sections and warnings.
- `PATCH` renames a thread and can replace its default context references.
- `DELETE` soft-deletes the thread; retention still applies to stored copies.
- `COMPANION_RETENTION_DAYS` (default 90) hides expired threads and is exposed
  as `retention_days` on every conversation.
- Retention data class `companion_conversations` deletes companion messages and
  conversations older than the policy cutoff. It filters on
  `metadata_json.surface = "companion"`, so Copilot and other collaboration
  threads are not purged by mistake.

## Handoff

`POST /api/v1/companion/conversations/{id}/handoff` accepts:

| Type | Result | Permission |
| --- | --- | --- |
| `task` | New task with the conversation summary | `work.write` |
| `report` | Task with `category=report_request` and `ai_required=true` | `work.write` |
| `workforce` | Workforce run on a configured agent | `work.write` + `ai.read` |
| `investigation` | Copilot investigation using conversation machine/line refs | `copilot.use` |
| `approval` | New task plus pending approval | `work.write` |

Every handoff writes an assistant message with handoff metadata and an audit
event. Approval handoffs preserve separation of duties: the requester cannot
decide their own request. Handoffs never execute a consequential action.

## Frontend

- `/companion` is a three-pane workspace: searchable conversation list, live
  thread with citations and source labels, and context/handoff panels.
- `CompanionConversation` is reused in the global slide-over, Production
  machine detail, Inbox item detail, Copilot and Workforce pages.
- Production and Inbox pass structured `machine` or `work_item` references.
  Copilot passes a `conversation` reference. Workforce passes a human-readable
  context label.
- The UI shows empty states, loading states and errors. It does not fabricate
  citations, messages or handoff results.

## Configuration

```dotenv
COMPANION_ENABLED=true
COMPANION_RETENTION_DAYS=90
COMPANION_MAX_CONTEXT_ITEMS=24
COMPANION_MAX_CONTEXT_CHARS=16000
COMPANION_MAX_ITEM_CHARS=1200
COMPANION_MAX_HISTORY_MESSAGES=16
COMPANION_MAX_CONVERSATIONS=5
COMPANION_MAX_WORK_ITEMS=8
COMPANION_MAX_TASKS=8
COMPANION_MAX_DOCUMENTS=4
COMPANION_MAX_KNOWLEDGE=6
COMPANION_MAX_DECISIONS=6
COMPANION_INDUSTRIAL_WINDOW_HOURS=24
COMPANION_LLM_MAX_TOKENS=1000
COMPANION_LLM_TEMPERATURE=0.2
COMPANION_ACTION_EXPIRY_HOURS=168
```

`COMPANION_ENABLED=false` disables new messages but leaves stored threads
readable.

## Verification

```bash
cd backend
.venv/bin/ruff check app tests
.venv/bin/python -m pytest tests/test_companion.py
cd ../frontend
npm test
npm run lint
npm run build
```

Focused backend coverage:

- conversation create, search, rename, delete and expiry;
- automatic and explicit context citations;
- permission denial for missing `work.read`;
- cross-tenant conversation and reference isolation, including generic
  collaboration detail/message/list bypass attempts;
- task, report, investigation, approval and workforce handoffs;
- separation of duties on a companion-created approval;
- retention purge of expired companion conversations.

## Known limitations

- Document and knowledge retrieval is keyword-based over extracted text, not a
  vector search.
- Industrial context uses the existing Copilot evidence retriever and is
  bounded to matching machines or lines in the configured time window.
- The companion cannot send email, Teams or WhatsApp messages; those require a
  configured connector and an approved action.
- No live customer historian or cPanel deployment was used to verify this
  layer.
