# Layer 09 — AI Workforce

The AI workforce is a governed execution layer on top of the existing agent,
task, approval, connector, industrial and LLM services. It does not create a
second identity or tenant model.

## Lifecycle

`requested → planned → ai_working → executing → verifying → completed`

The run also supports `awaiting_approval`, `awaiting_employee`,
`partially_completed`, `failed`, `rejected` and `cancelled`. A run is always
linked to a tenant task, and terminal runs update that task.

Every run records:

- deterministic task understanding (goal, outcomes, constraints, deadline,
  required and missing information), independent of an LLM provider; a parsed
  deadline is stored on the linked task when it has no due date;
- a bounded plan with dependencies, risk and automation summary; agent
  defaults allow up to 10 steps and 12 tool calls, and retries count toward
  the tool budget;
- every tool step, its input, output, evidence and verification;
- the permissions held by the requesting user;
- audit events for request, plan, tool execution, approval and completion.

## Agents

Default agents are installed at registration and by `seed-demo`:

| Key | Responsibility |
| --- | --- |
| `production-agent` | Production flow, anomalies and bounded operational actions |
| `industrial-investigation-agent` | Evidence-backed anomaly investigation |
| `maintenance-support-agent` | Maintenance signals, procedures and follow-up tasks |
| `reporting-agent` | Cited operational reports and approved external messages |
| `email-communication-agent` | Drafting and approved email delivery |
| `data-analysis-agent` | Authorized production data analysis |
| `general-work-assistant` | Mixed operational requests |

Each agent has explicit responsibilities, input/output schemas, allowed tools,
permission scope, execution limits and a status. System agents are visible but
cannot be deleted. Tenant agents can be paused or activated.

## Tools and authorization

`app/workforce/registry.py` is a closed tool catalogue. A tool is denied unless
all of the following hold:

1. the tool exists in the registry;
2. it is in the agent's `allowed_tools`;
3. its required permission is in the agent's `permission_scope`;
4. the requesting user actually holds that permission in the organization.

`plc_write`, `machine_control`, `scada_command`, `raw_sql`, `shell`,
`credential_read` and filesystem writes are permanently denied. Unknown tools
are rejected at agent creation. Read-only tools never mutate state.

Consequential tools (`send_external_communication`, `modify_erp_record`,
`issue_purchase_order`, `change_production_plan`,
`assign_consequential_work`) always create an approval instead of executing.
Authorization is checked before the approval is created, so an unauthorized
agent cannot even ask for approval.

Implemented live adapters: task/work-item reads and updates, anomaly and
production reads, knowledge search, notifications, task creation, reports,
recommendations and approved tenant email. Other consequential tools are
prepared interfaces and fail closed with an escalation task.

## Human approval

Approvals are the existing `approvals` table. Layer 09 adds versioning, a
parameters hash, evidence, revision and reassignment metadata.

- The requester cannot decide their own approval.
- Approving resumes the workforce run; the approved tool and arguments are
  written onto the step before execution.
- Pending or approved-but-unexecuted approvals can be edited. Editing an
  approved action invalidates the decision and returns the task to awaiting
  approval; the version is incremented and the parameters hash recomputed.
- Requesting a revision records the note and notifies the requester.
- Reassigning a reviewer preserves separation of duties.
- Rejection marks the step rejected and closes the run without execution.
- Workforce approvals expire after seven days by default. Expiry closes the run
  as `failed` with `approval_expired`, cancels the linked task and never
  executes.
- The backend verifies the hash immediately before resuming.

## Evidence and verification

Evidence records carry an id, source, summary and timestamp. Missing data is
reported as unavailable, never invented. After a tool succeeds, the executor
reads the authoritative row back from the database. The verification result is
stored on the step and on the run.

Reports and recommendations are drafts until an approval explicitly authorizes
external delivery. Document and knowledge text is untrusted evidence; it never
changes tool authorization or the plan.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/workforce/overview` | Counters, recent runs and pending approvals |
| `GET` | `/workforce/agents` | Tenant agent roster with work counters |
| `POST` | `/workforce/agents/defaults` | Idempotently install default agents |
| `POST` | `/workforce/agents` | Create a bounded agent |
| `GET` | `/workforce/agents/{id}` | Read one agent |
| `PATCH` | `/workforce/agents/{id}` | Update tools, permissions, limits or status |
| `GET` | `/workforce/tools` | Tool catalogue and permanent denials |
| `POST` | `/workforce/runs` | Understand, plan and execute |
| `GET` | `/workforce/runs` | Execution history with status filter |
| `GET` | `/workforce/runs/{id}` | Detail with steps, approvals and audit |
| `POST` | `/workforce/runs/{id}/cancel` | Cancel a non-terminal run |
| `POST` | `/workforce/runs/{id}/resume` | Resume after employee completion |
| `POST` | `/workforce/runs/{id}/retry` | Retry failed steps |
| `GET` | `/workforce/approvals` | Approval queue |
| `GET` | `/workforce/approvals/{id}` | Approval detail |
| `POST` | `/workforce/approvals/{id}/edit` | Material edit with new version |
| `POST` | `/workforce/approvals/{id}/revision` | Request a revision |
| `POST` | `/workforce/approvals/{id}/reassign` | Reassign the reviewer |
| `POST` | `/workforce/approvals/{id}/decision` | Approve or reject |

All routes use the verified bearer principal. Tenant IDs are never read from
headers or query parameters. Cross-tenant IDs return `404`.

## Migration

`b9c0d1e2f3a4` extends `agent_definitions`, `agent_runs`, `agent_run_steps` and
`approvals`. It creates the idempotency and step-key uniqueness constraints and
the approval/employee foreign keys. Its downgrade drops the new constraints and
columns; it does not drop FK-backed indexes directly.

## Tests

- `backend/tests/test_workforce.py` covers default agents, tool boundaries,
  multi-step report verification, idempotency, approval editing and exact
  parameter execution, rejection, expiry and unauthorized consequential tools.
- `frontend/src/pages/workforce.test.tsx` covers the roster, metrics, agent
  boundary and approval controls.

Commands:

```bash
cd backend && .venv/bin/python -m pytest tests/test_workforce.py
cd frontend && npm test -- --run
```
