# Layer 08 — Unified Inbox

The Unified Inbox is a tenant-scoped read model over the work already stored in
the platform. It does not copy work items, tasks, anomalies, documents or Copilot
investigations into a second queue. Every card points at the owning record, and
every mutation is routed to that record and written to the audit trail.

## Sources

| Source | Owning entity | Inbox item type |
| --- | --- | --- |
| Email, WhatsApp Business, Teams, Slack, Canary, ERP, CRM, custom connectors | `WorkItem` (plus linked `Task`) | `work_item` |
| Internal tasks and AI tasks without a work item | `Task` | `task` |
| Industrial alerts | `Anomaly` | `anomaly` |
| Uploaded documents without a work item or task | `Document` | `document` |
| Industrial Copilot investigations | `CopilotInvestigation` | `copilot_investigation` |

Work items linked to a task render as one `work_item` card and include the task
status, AI executions, approvals, comments and documents. Standalone tasks render
as `task` cards. This prevents duplicate cards for the same work.

## Categories

The API returns all applicable categories per item plus a primary category:

- `all`
- `needs_attention`
- `my_tasks`
- `ai_working`
- `ai_partially_completed`
- `ai_completed`
- `awaiting_approval`
- `waiting_on_others`
- `industrial_alerts`
- `completed`

`my_tasks` is resolved against the authenticated user's employee record. The
frontend never sends a tenant header; the organization comes from the verified
bearer session.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/inbox/items` | Filter, search, sort and page the queue |
| `GET` | `/api/v1/inbox/poll` | Revision and counts for polling and navigation badges |
| `GET` | `/api/v1/inbox/items/{item_type}/{item_id}` | Detail with comments, AI runs, approvals, documents, recommendations and audit events |
| `POST` | `/api/v1/inbox/items` | Create a manual work item |
| `PATCH` | `/api/v1/inbox/items/{item_type}/{item_id}/assignment` | Assign or reassign |
| `PATCH` | `/api/v1/inbox/items/{item_type}/{item_id}/priority` | Change priority |
| `PATCH` | `/api/v1/inbox/items/{item_type}/{item_id}/status` | Transition status |
| `POST` | `/api/v1/inbox/items/{item_type}/{item_id}/resolve` | Resolve work, task or alert |
| `POST` | `/api/v1/inbox/items/{item_type}/{item_id}/reopen` | Reopen a resolved item |
| `POST` | `/api/v1/inbox/items/{item_type}/{item_id}/comments` | Add a comment |

All routes require `work.read` for reads and `work.write` for writes. Anomaly
cards additionally require `industrial.read`; investigation cards require
`copilot.read` or `copilot.manage`, and users without `copilot.manage` see only
their own investigations. Approval decisions still go through the existing
`/approvals/{id}/decision` route and `approval.decide` permission, including the
separation-of-duties check.

## Data model changes

Migration `a8b9c0d1e2f3` adds:

- `work_items.created_by_user_id`, `resolved_at`, `resolved_by_user_id`
- `anomalies.assigned_employee_id`, `priority`
- `inbox_comments` for comments on items that are not tasks

Task comments continue to live in `task_comments`. Inbox detail merges
`inbox_comments` and `task_comments` so the user sees one comment stream.

## Notifications

`NotificationService` now creates inbox notifications for:

- high-priority or urgent unassigned work
- work assigned to an employee
- approval requests to users with `approval.decide`, excluding the requester
- approval decisions to the requester
- AI execution success or failure
- overdue work and tasks

Notifications use `entity_type="inbox_item"` and
`entity_id="{item_type}:{item_id}"` so the frontend can deep-link to the item.
Dedupe keys prevent repeated overdue and creation notifications.

Cron task `inbox-overdue` scans overdue work items and tasks per organization and
creates deduped notifications. It does not mutate the owning records.

## Frontend

- Route `/inbox`; page `src/pages/inbox.tsx`.
- Typed client `src/lib/api/inbox.ts`; hooks `src/lib/hooks/use-inbox.ts`.
- Category tabs, source/status/priority/owner filters, search, sorting and
  pagination.
- Two-pane queue and detail view with assignment, priority, status, resolve,
  reopen, comments, approvals, AI executions, documents, recommendations, source
  payload and audit trail.
- The sidebar badge uses `/inbox/poll` and never hardcodes a count.
- Notification deep links resolve to `/inbox?item={item_type}:{item_id}`.
- Empty and error states are rendered when the API has no records. There are no
  demo fixtures.

## Verification

```bash
cd backend && .venv/bin/alembic upgrade head
cd backend && .venv/bin/python -m pytest tests/test_inbox.py
cd backend && .venv/bin/ruff check app tests alembic
cd frontend && npm test
cd frontend && npm run typecheck
cd frontend && npm run lint
cd frontend && npm run build
```
