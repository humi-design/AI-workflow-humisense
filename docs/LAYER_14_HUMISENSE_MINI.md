# Layer 14 — Humisense Mini

Humisense Mini is a floating, compact, actionable inbox. It is deliberately not
a large chatbot window. The assistant stays available from any workspace route,
shows the most important work first and keeps every action connected to the
existing Inbox, Companion, Copilot and approval services.

## Product surface

The expanded panel has four compact regions:

1. **Mini header** — Humisense mark, open work count, resolved count, last
   update time, full-inbox expand button, settings and collapse.
2. **Source filters** — All, Email, Teams, Slack, WhatsApp, Production and AI
   Workforce. A source is shown only when it has current work or an active
   connector. `All` is always available.
3. **Work list or notifications** — the default view shows up to 20 open items
   from the selected source. The notifications view aggregates pending
   approvals, new important work, AI execution results, production alerts and
   failed AI tasks.
4. **Compact AI companion** — ask, summarize, draft or create a task. The panel
   shows the latest answer and a link to the full Companion conversation.

The collapsed state is a small launcher with an optional badge. The expanded
panel is width-constrained on desktop and inset on mobile.

## Quick actions

Each work item supports the actions that apply to it:

- **Open** — opens the item in the full Inbox.
- **Assign to me** — uses the existing audited Inbox assignment endpoint.
- **Ask AI** — opens the Companion with the item as context.
- **Open Industrial Copilot** — available for production and anomaly items.
- **Review approval** — opens the pending approval in the Inbox.
- **Mark resolved** — uses the existing audited resolve endpoint when the item
  type and status permit it.

The panel never mutates local-only state. Successful actions invalidate the Mini
summary and Inbox queries so counts and lists reflect the server.

## AI companion

- `Ask` sends a grounded Companion message. Python-computed evidence and
  citations remain authoritative; the Mini only displays the answer.
- `Task` uses the Companion handoff endpoint to create a real task. The response
  exposes an `Open task` link.
- Suggested prompts cover work summarization and response drafting.
- `Open full conversation` navigates to `/companion`.

## Preferences

Preferences are stored in browser local storage per user and organization:

- default source;
- configurable keyboard shortcut (default `Alt + M`);
- notification badge visibility;
- collapsed or expanded state.

The shortcut is ignored while focus is inside an input, textarea, select or
content-editable element. `Escape` collapses the panel.

## Backend

No migration is required. Layer 14 reuses the unified Inbox, notifications,
Companion and Copilot services.

| Method and path | Purpose | Permission |
| --- | --- | --- |
| `GET /api/v1/mini/summary` | Open/resolved counts, source availability, current employee and badge | `work.read` |
| `GET /api/v1/mini/notifications` | Actionable approval, work, AI and production notifications | `work.read` |
| `GET /api/v1/inbox/items?source_group=...` | Filter inbox items by Mini source group | `work.read` |

`GET /api/v1/inbox/poll` now also returns `source_counts`,
`status_counts` and `current_employee_id` for compact refresh without loading
the full inbox payload.

Source groups are server-side:

- Email: `email`
- Teams: `teams`
- Slack: `slack`
- WhatsApp: `whatsapp_business`
- Production: `canary`, `industrial_alert`, `ml`, `mqtt`, `opcua`
- AI Workforce: `ai_task`, `ai_workforce`, `workforce`, `copilot`

Open work excludes resolved statuses (`completed`, `resolved`, `dismissed`) and
other closed statuses (`failed`, `cancelled`, `rejected`). Failed AI tasks are
still surfaced as notifications even though they are not open work.

All reads use the verified principal and organization scope. Cross-tenant
identifiers return `404`.

## Frontend

- `components/mini/mini-assistant.tsx` — launcher, panel, source filters, quick
  actions, notifications, AI input and settings dialog.
- `lib/api/mini.ts` — typed summary and notification client.
- `lib/hooks/use-mini.ts` — summary polling (60 seconds) and on-demand
  notification feed.
- `lib/mini-preferences.ts` — persistence, shortcut parsing and matching.
- Mounted once in `components/layout/app-shell.tsx`.

The collapsed state polls only the compact summary. The item list and
notification feed are fetched on demand and capped at 20 entries.

## Verification

```text
Backend: 208 passed
Frontend: 53 passed in 16 files
Playwright: 7 passed
Frontend lint/typecheck/build: passed
Ruff check/format: passed
Alembic head: 305df85840d1 (no Layer 14 migration)
```

Tests:

- `backend/tests/test_mini.py`
- `frontend/src/components/mini/mini-assistant.test.tsx`
- `frontend/e2e/mini.spec.ts`

The Playwright test server sets `REGISTRATION_IP_LIMIT=50` because the suite
registers a fresh tenant per test and the default limit is five per hour.
