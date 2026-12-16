# Layer 12 — Organizational memory

The organizational memory engine stores durable facts, decisions, procedures,
machine history and prior outcomes so Copilot, Companion and AI Workforce can
retrieve them with provenance instead of re-deriving them from raw data.

## Data model

| Table | Purpose |
| --- | --- |
| `memory_records` | Canonical record, verification state, access scope and retention |
| `memory_chunks` | Retrieval chunks with embedding payload and source section |
| `memory_versions` | Immutable snapshots for every create/update/correction |
| `memory_feedback` | Append-only confirm, correct, outdated, incorrect and missing-context feedback |
| `memory_learning_events` | Outcome and repeated-pattern events linked to records |

Migration head: `25498d2347d0`.

## Access and verification

- Every lookup resolves the organization from the verified principal. The
  service, not only the route, applies the tenant clause.
- `organization` records are visible to the tenant; `department` records require
  the caller's employee department; `private` records are owner-only.
- `memory.read` is required for retrieval. Writes use `memory.write`; feedback
  and learning events use `memory.feedback`; full tenant visibility uses
  `memory.manage`.
- Verification status is `unverified`, `verified`, `outdated` or `incorrect`.
  Corrections create a new version and verify the record. Outdated and incorrect
  feedback change the status without deleting history.

## Retrieval

Search supports `keyword`, `semantic` and `hybrid` modes. The local
`local-hash-v1` embedder is deterministic and requires no external service.
Ranking combines lexical match, cosine similarity, source trust, verification
status and recency. Results include a `memory:{record_id}` citation and the
matched chunk. Duplicate records are excluded from retrieval.

## Ingestion

Supported paths:

- manual record creation;
- document upload or an existing document;
- completed task results;
- Copilot investigations;
- workflow run outcomes;
- knowledge records;
- connected records.

Deduplication uses SHA-256 content hashing plus `source`/`source_id` idempotency.
A duplicate is linked with `duplicate_of_id` and does not create a second
retrieval target.

## Integrations

- Copilot adds memory evidence to investigations and intent detection.
- Companion adds a permission-filtered memory section to conversation context.
- AI Workforce exposes the `search_memory` tool.
- Retention includes the `memory_records` data class.

## Frontend

`/memory` provides search, type/status filters, record creation, document
ingest, detail, version history, feedback and deletion. It uses the typed
`lib/api/memory.ts` client and renders empty states when no records exist.

## Verification

```text
Backend: 202 passed
Frontend: 44 passed in 13 files
Playwright: 5 passed
Frontend lint/typecheck/build: passed
Ruff check/format: passed
Alembic head: 25498d2347d0; downgrade/upgrade round trip passed
```
