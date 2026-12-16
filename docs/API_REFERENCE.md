# API reference

Generated from the FastAPI OpenAPI schema. Interactive docs are available at `/docs` when `ENABLE_DOCS=true`.

Base path: `/api/v1`. All data routes require a signed bearer access token unless noted.

The `/metrics` endpoint is outside the API prefix and is disabled in production unless `METRICS_TOKEN` is configured.

| Method and path | Summary | Module |
| --- | --- | --- |
| `GET /api/v1/agents` | List agents | `ai` |
| `POST /api/v1/agents` | Create an agent | `ai` |
| `GET /api/v1/agents/runs` | List agent runs | `ai` |
| `POST /api/v1/agents/runs/{run_id}/cancel` | Cancel an agent run | `ai` |
| `GET /api/v1/agents/runs/{run_id}/steps` | List agent run steps | `ai` |
| `POST /api/v1/agents/{agent_id}/runs` | Run an agent | `ai` |
| `PATCH /api/v1/ai-executions/{execution_id}/complete` | Record the result of an AI execution | `work` |
| `POST /api/v1/ai/complete` | Run a provider-independent completion | `ai` |
| `GET /api/v1/ai/models` | List configured models and provider capabilities | `ai` |
| `GET /api/v1/ai/providers` | List LLM providers | `ai` |
| `POST /api/v1/ai/providers` | Create an LLM provider | `ai` |
| `DELETE /api/v1/ai/providers/{provider_id}` | Delete an LLM provider | `ai` |
| `PATCH /api/v1/ai/providers/{provider_id}` | Update an LLM provider | `ai` |
| `POST /api/v1/ai/providers/{provider_id}/rotate-key` | Rotate a provider API key | `ai` |
| `POST /api/v1/ai/providers/{provider_id}/test` | Test an LLM provider | `ai` |
| `GET /api/v1/ai/routing-policies` | List LLM routing policies | `ai` |
| `POST /api/v1/ai/routing-policies` | Create an LLM routing policy | `ai` |
| `PATCH /api/v1/ai/routing-policies/{policy_id}` | Update an LLM routing policy | `ai` |
| `DELETE /api/v1/ai/routing-policies/{policy_id}` | Delete an LLM routing policy | `ai` |
| `GET /api/v1/ai/usage` | LLM usage summary | `ai` |
| `GET /api/v1/ai/usage/events` | LLM request, latency, token and fallback event log | `ai` |
| `GET /api/v1/anomalies` | List anomalies | `industrial` |
| `POST /api/v1/anomalies` | Record an anomaly | `industrial` |
| `PATCH /api/v1/anomalies/{anomaly_id}` | Update an anomaly | `industrial` |
| `GET /api/v1/approvals` | List approvals | `work` |
| `GET /api/v1/approvals/{approval_id}` | Get an approval | `work` |
| `POST /api/v1/approvals/{approval_id}/decision` | Approve or reject a proposed action | `work` |
| `POST /api/v1/approvals/{approval_id}/result` | Record execution and verification results | `work` |
| `GET /api/v1/audit-events` | List audit events | `operations` |
| `GET /api/v1/audit-events/export` | Export audit events with a SHA-256 manifest | `operations` |
| `GET /api/v1/audit-events/verify` | Verify the audit hash chain | `operations` |
| `GET /api/v1/auth/csrf` | Issue a CSRF token | `authentication` |
| `GET /api/v1/auth/email-delivery/{outbox_id}` | Read transactional email delivery status | `authentication` |
| `POST /api/v1/auth/email-verification/confirm` | Confirm an email address | `authentication` |
| `POST /api/v1/auth/email-verification/request` | Request an email verification message | `authentication` |
| `POST /api/v1/auth/invitations/accept` | Accept an organization invitation | `authentication` |
| `POST /api/v1/auth/login` | Sign in | `authentication` |
| `POST /api/v1/auth/logout` | Revoke the current session | `authentication` |
| `POST /api/v1/auth/logout-all` | Revoke every session for this user | `authentication` |
| `GET /api/v1/auth/me` | Current principal and memberships | `authentication` |
| `POST /api/v1/auth/mfa/activate` | Activate TOTP and return one-time recovery codes | `authentication` |
| `POST /api/v1/auth/mfa/disable` | Disable MFA after reauthentication | `authentication` |
| `POST /api/v1/auth/mfa/enroll` | Start TOTP enrollment | `authentication` |
| `POST /api/v1/auth/mfa/recovery-codes/regenerate` | Regenerate one-time recovery codes | `authentication` |
| `GET /api/v1/auth/mfa/status` | Read MFA status for the current user | `authentication` |
| `POST /api/v1/auth/mfa/verify` | Complete an MFA challenge | `authentication` |
| `GET /api/v1/auth/organizations` | Organizations available to the current user | `authentication` |
| `GET /api/v1/auth/passkeys` | List the current user's passkeys | `authentication` |
| `POST /api/v1/auth/passkeys/login/options` | Start passwordless passkey sign-in | `authentication` |
| `POST /api/v1/auth/passkeys/login/verify` | Finish passwordless passkey sign-in | `authentication` |
| `POST /api/v1/auth/passkeys/register/options` | Start passkey registration | `authentication` |
| `POST /api/v1/auth/passkeys/register/verify` | Finish passkey registration | `authentication` |
| `DELETE /api/v1/auth/passkeys/{passkey_id}` | Delete a passkey after password re-authentication | `authentication` |
| `POST /api/v1/auth/password-reset/confirm` | Complete a password reset | `authentication` |
| `POST /api/v1/auth/password-reset/request` | Request a password reset | `authentication` |
| `POST /api/v1/auth/refresh` | Rotate the refresh token | `authentication` |
| `POST /api/v1/auth/register` | Register an organization and its owner | `authentication` |
| `GET /api/v1/auth/sessions` | Active sessions | `authentication` |
| `DELETE /api/v1/auth/sessions/{session_id}` | Revoke one of the current user's sessions | `authentication` |
| `POST /api/v1/auth/step-up` | Re-authenticate for a sensitive action | `authentication` |
| `POST /api/v1/auth/switch-organization` | Switch the active organization | `authentication` |
| `GET /api/v1/connected-accounts` | List connected accounts | `integrations` |
| `POST /api/v1/connected-accounts` | Create a connected account | `integrations` |
| `GET /api/v1/canary/overview` | Canary connections, tag counts and freshness | `connectors` |
| `POST /api/v1/canary/connections` | Create a Canary historian connection | `connectors` |
| `GET /api/v1/canary/connections` | List Canary connections | `connectors` |
| `GET /api/v1/canary/connections/{connector_id}` | Get a Canary connection | `connectors` |
| `POST /api/v1/canary/connections/{connector_id}/test` | Test Canary authentication, reachability and license | `connectors` |
| `GET /api/v1/canary/connections/{connector_id}/health` | Read the latest Canary health check | `connectors` |
| `GET /api/v1/canary/connections/{connector_id}/health/history` | List Canary health checks | `connectors` |
| `POST /api/v1/canary/connections/{connector_id}/discover` | Discover Canary views, assets and tags | `connectors` |
| `GET /api/v1/canary/connections/{connector_id}/nodes` | Browse the Canary tag hierarchy | `connectors` |
| `GET /api/v1/canary/connections/{connector_id}/assets` | List discovered Canary assets | `connectors` |
| `GET /api/v1/canary/connections/{connector_id}/tags` | List discovered Canary tags | `connectors` |
| `POST /api/v1/canary/connections/{connector_id}/tags/select` | Select or deselect Canary tags | `connectors` |
| `PATCH /api/v1/canary/connections/{connector_id}/tags/{tag_id}/mapping` | Map a Canary tag to a machine or line | `connectors` |
| `POST /api/v1/canary/connections/{connector_id}/mapping/auto` | Suggest exact-match machine mappings | `connectors` |
| `GET /api/v1/canary/tags/{tag_id}/mapping-history` | Read Canary mapping history | `connectors` |
| `GET /api/v1/canary/connections/{connector_id}/properties` | Read Canary tag properties | `connectors` |
| `GET /api/v1/canary/connections/{connector_id}/qualities` | Translate Canary quality codes | `connectors` |
| `GET /api/v1/canary/connections/{connector_id}/aggregates` | List Canary aggregates | `connectors` |
| `POST /api/v1/canary/connections/{connector_id}/preview` | Preview bounded Canary data | `connectors` |
| `POST /api/v1/canary/connections/{connector_id}/latest` | Read latest Canary values | `connectors` |
| `POST /api/v1/canary/connections/{connector_id}/live/start` | Start a Canary live-data context | `connectors` |
| `POST /api/v1/canary/connections/{connector_id}/live/poll` | Poll a Canary live-data context | `connectors` |
| `POST /api/v1/canary/connections/{connector_id}/live/stop` | Stop a Canary live-data context | `connectors` |
| `GET /api/v1/canary/connections/{connector_id}/sync` | Read Canary synchronization state | `connectors` |
| `PATCH /api/v1/canary/connections/{connector_id}/sync` | Update Canary synchronization settings | `connectors` |
| `POST /api/v1/canary/connections/{connector_id}/sync/run` | Run a bounded Canary synchronization | `connectors` |
| `POST /api/v1/canary/connections/{connector_id}/sync/pause` | Pause Canary synchronization | `connectors` |
| `POST /api/v1/canary/connections/{connector_id}/sync/resume` | Resume Canary synchronization | `connectors` |
| `GET /api/v1/connectors` | List connectors | `connectors` |
| `POST /api/v1/connectors` | Create a connector | `connectors` |
| `GET /api/v1/connectors/catalog` | List supported connector definitions | `connectors` |
| `GET /api/v1/connectors/{connector_id}` | Get a connector | `connectors` |
| `PATCH /api/v1/connectors/{connector_id}` | Update a connector | `connectors` |
| `POST /api/v1/connectors/{connector_id}/connect` | Connect and authenticate a connector | `connectors` |
| `POST /api/v1/connectors/{connector_id}/csv` | Upload CSV records to a CSV connector | `connectors` |
| `GET /api/v1/connectors/{connector_id}/deliveries` | List connector deliveries | `connectors` |
| `POST /api/v1/connectors/{connector_id}/disconnect` | Disconnect a connector | `connectors` |
| `GET /api/v1/connectors/{connector_id}/health` | Get connector health | `connectors` |
| `GET /api/v1/connectors/{connector_id}/quarantine` | List quarantined connector records | `connectors` |
| `POST /api/v1/connectors/{connector_id}/quarantine/{quarantine_id}/discard` | Discard a quarantined record | `connectors` |
| `POST /api/v1/connectors/{connector_id}/quarantine/{quarantine_id}/retry` | Replay a quarantined record | `connectors` |
| `GET /api/v1/connectors/{connector_id}/runs` | List connector runs | `connectors` |
| `POST /api/v1/connectors/{connector_id}/sync` | Poll a connector and ingest its records | `connectors` |
| `POST /api/v1/connectors/{connector_id}/test` | Authenticate and health-check a connector | `connectors` |
| `POST /api/v1/connectors/{connector_id}/webhook-secret` | Rotate a webhook signing secret | `connectors` |
| `GET /api/v1/conversations` | List conversations | `collaboration` |
| `POST /api/v1/conversations` | Create a conversation | `collaboration` |
| `GET /api/v1/conversations/{conversation_id}` | Get a conversation | `collaboration` |
| `GET /api/v1/conversations/{conversation_id}/messages` | List messages | `collaboration` |
| `POST /api/v1/conversations/{conversation_id}/messages` | Append a message | `collaboration` |
| `GET /api/v1/departments` | List departments | `people` |
| `POST /api/v1/departments` | Create a department | `people` |
| `DELETE /api/v1/departments/{department_id}` | Archive a department | `people` |
| `GET /api/v1/departments/{department_id}` | Get a department | `people` |
| `PATCH /api/v1/departments/{department_id}` | Update a department | `people` |
| `GET /api/v1/documents` | List documents | `collaboration` |
| `POST /api/v1/documents` | Register a document | `collaboration` |
| `POST /api/v1/documents/upload` | Upload a document | `collaboration` |
| `DELETE /api/v1/documents/{document_id}` | Archive a document | `collaboration` |
| `GET /api/v1/documents/{document_id}` | Get a document | `collaboration` |
| `PATCH /api/v1/documents/{document_id}` | Update document metadata | `collaboration` |
| `GET /api/v1/documents/{document_id}/download` | Download a document version | `collaboration` |
| `GET /api/v1/documents/{document_id}/versions` | List document versions | `collaboration` |
| `POST /api/v1/documents/{document_id}/versions` | Upload a new document version | `collaboration` |
| `GET /api/v1/employees` | List employees | `people` |
| `POST /api/v1/employees` | Create an employee | `people` |
| `DELETE /api/v1/employees/{employee_id}` | Deactivate an employee | `people` |
| `GET /api/v1/employees/{employee_id}` | Get an employee | `people` |
| `PATCH /api/v1/employees/{employee_id}` | Update an employee | `people` |
| `GET /api/v1/health` | Health summary | `health` |
| `GET /api/v1/health/live` | Liveness probe | `health` |
| `GET /api/v1/health/operations` | Operational health | `health` |
| `GET /api/v1/health/ready` | Readiness probe | `health` |
| `GET /api/v1/inbox/items` | List the unified inbox queue | `work` |
| `POST /api/v1/inbox/items` | Create a manual work item from the inbox | `work` |
| `GET /api/v1/inbox/items/{item_type}/{item_id}` | Read an inbox item with AI work, approvals, comments and audit | `work` |
| `PATCH /api/v1/inbox/items/{item_type}/{item_id}/assignment` | Assign or reassign an inbox item | `work` |
| `PATCH /api/v1/inbox/items/{item_type}/{item_id}/priority` | Change an inbox item priority | `work` |
| `PATCH /api/v1/inbox/items/{item_type}/{item_id}/status` | Transition an inbox item status | `work` |
| `POST /api/v1/inbox/items/{item_type}/{item_id}/resolve` | Resolve an inbox item | `work` |
| `POST /api/v1/inbox/items/{item_type}/{item_id}/reopen` | Reopen an inbox item | `work` |
| `POST /api/v1/inbox/items/{item_type}/{item_id}/comments` | Add a comment to an inbox item | `work` |
| `GET /api/v1/inbox/poll` | Read inbox revision, category, source and status counts | `work` |
| `GET /api/v1/mini/summary` | Compact Mini counts, source availability, current employee and badge | `work` |
| `GET /api/v1/mini/notifications` | Actionable Mini approvals, work, AI and production notifications | `work` |
| `GET /api/v1/industrial-tags` | List industrial tags | `industrial` |
| `POST /api/v1/industrial-tags` | Create an industrial tag | `industrial` |
| `GET /api/v1/industrial-tags/{tag_id}/aggregate` | Aggregate readings into fixed time buckets | `industrial` |
| `GET /api/v1/industrial-tags/{tag_id}/readings` | List readings for a tag | `industrial` |
| `GET /api/v1/knowledge-records` | List knowledge records | `collaboration` |
| `POST /api/v1/knowledge-records` | Create a knowledge record | `collaboration` |
| `DELETE /api/v1/knowledge-records/{record_id}` | Archive a knowledge record | `collaboration` |
| `GET /api/v1/knowledge-records/{record_id}` | Get a knowledge record | `collaboration` |
| `PATCH /api/v1/knowledge-records/{record_id}` | Update a knowledge record | `collaboration` |
| `GET /api/v1/machines` | List machines | `industrial` |
| `POST /api/v1/machines` | Create a machine | `industrial` |
| `GET /api/v1/meta` | Service metadata | `meta` |
| `GET /api/v1/ml/models` | List ML model versions | `ml` |
| `POST /api/v1/ml/models/train` | Legacy synchronous baseline training | `ml` |
| `GET /api/v1/ml/models/{model_id}/health` | Legacy ML model health | `ml` |
| `POST /api/v1/ml/models/{model_id}/predict` | Legacy value scoring | `ml` |
| `GET /api/v1/ml/predictions` | List legacy ML predictions | `ml` |
| `POST /api/v1/ml/assessment` | Profile data and assess suitability | `ml` |
| `POST /api/v1/ml/method-recommendations` | Recommend or refuse a method | `ml` |
| `GET /api/v1/ml/data-quality/{machine_id}` | Per-sensor quality reports | `ml` |
| `POST /api/v1/ml/inference/anomaly` | Run robust z-score, EWMA or Isolation Forest inference | `ml` |
| `POST /api/v1/ml/inference/forecast` | Run chronological forecast inference | `ml` |
| `POST /api/v1/ml/inference/classify` | Classifier gate; returns `not_trained` without probability | `ml` |
| `POST /api/v1/ml/inference/production` | Throughput, rejection rate and trend | `ml` |
| `GET /api/v1/ml/findings` | List structured findings | `ml` |
| `GET /api/v1/ml/findings/{finding_id}` | Read one finding with evidence and limitations | `ml` |
| `POST /api/v1/ml/findings/{finding_id}/feedback` | Record human feedback | `ml` |
| `POST /api/v1/ml/findings/{finding_id}/acknowledge` | Acknowledge a finding | `ml` |
| `POST /api/v1/ml/findings/{finding_id}/resolve` | Resolve a finding | `ml` |
| `GET /api/v1/ml/models/{model_name}/versions` | Version history | `ml` |
| `GET /api/v1/ml/models/{model_name}/versions/{version}` | Read a version | `ml` |
| `POST /api/v1/ml/models/{model_name}/train` | Queue a training job | `ml` |
| `POST /api/v1/ml/models/{model_name}/versions/{version}/promote` | Promote to shadow or active | `ml` |
| `POST /api/v1/ml/models/{model_name}/versions/{version}/rollback` | Activate a previously validated version | `ml` |
| `POST /api/v1/ml/models/{model_name}/versions/{version}/retire` | Retire a version | `ml` |
| `GET /api/v1/ml/training-jobs/{job_id}` | Read a training job | `ml` |
| `GET /api/v1/ml/drift/{machine_id}` | PSI/KS drift monitoring | `ml` |
| `GET /api/v1/ml/feedback/summary` | Aggregated feedback | `ml` |
| `GET /api/v1/ml/overview` | Dashboard summary | `ml` |
| `GET /api/v1/ml/health` | ML engine health | `ml` |
| `GET /api/v1/ml/copilot/findings` | Stable advisory Copilot findings contract | `ml` |
| `GET /api/v1/copilot/actions` | List Copilot actions visible to the caller | `copilot` |
| `POST /api/v1/copilot/actions` | Draft an approval-gated Copilot action | `copilot` |
| `PATCH /api/v1/copilot/actions/{action_id}` | Edit a draft and invalidate an old approval | `copilot` |
| `POST /api/v1/copilot/actions/{action_id}/approve` | Approve or reject a submitted action | `copilot` |
| `POST /api/v1/copilot/actions/{action_id}/execute` | Execute an approved internal action | `copilot` |
| `POST /api/v1/copilot/actions/{action_id}/submit` | Submit a draft and create task plus approval | `copilot` |
| `GET /api/v1/copilot/context` | Assets, source availability and Copilot capabilities | `copilot` |
| `GET /api/v1/copilot/conversations` | List the caller's Copilot conversations | `copilot` |
| `POST /api/v1/copilot/conversations` | Create a Copilot conversation | `copilot` |
| `GET /api/v1/copilot/conversations/{conversation_id}` | Read messages and investigations | `copilot` |
| `POST /api/v1/copilot/conversations/{conversation_id}/messages` | Ask a grounded question | `copilot` |
| `GET /api/v1/copilot/investigations` | List investigations | `copilot` |
| `POST /api/v1/copilot/investigations` | Run an evidence-grounded investigation | `copilot` |
| `GET /api/v1/copilot/investigations/{investigation_id}` | Read evidence, facts, limits and recommendations | `copilot` |
| `GET /api/v1/copilot/knowledge` | List citable knowledge sources | `copilot` |
| `POST /api/v1/copilot/knowledge` | Upload and index a knowledge source | `copilot` |
| `DELETE /api/v1/copilot/knowledge/{document_id}` | Soft-delete a knowledge source | `copilot` |
| `GET /api/v1/copilot/recommendations` | List the caller's recommendations | `copilot` |
| `GET /api/v1/notifications` | List the caller's notifications | `operations` |
| `PATCH /api/v1/notifications/{notification_id}` | Update the caller's notification status | `operations` |
| `POST /api/v1/operations/alerts/evaluate` | Evaluate alert rules now | `operations-platform` |
| `GET /api/v1/operations/alerts/events` | List alert events | `operations-platform` |
| `POST /api/v1/operations/alerts/events/{event_id}/acknowledge` | Acknowledge an alert | `operations-platform` |
| `GET /api/v1/operations/alerts/rules` | List alert rules | `operations-platform` |
| `POST /api/v1/operations/alerts/rules` | Create an alert rule | `operations-platform` |
| `GET /api/v1/operations/retention/data-classes` | List retention data classes | `operations-platform` |
| `POST /api/v1/operations/retention/execute` | Run a retention policy | `operations-platform` |
| `GET /api/v1/operations/retention/policies` | List retention policies | `operations-platform` |
| `PUT /api/v1/operations/retention/policies` | Create or update a retention policy | `operations-platform` |
| `GET /api/v1/operations/retention/runs` | List retention runs | `operations-platform` |
| `GET /api/v1/organizations/current` | Read the current organization | `organizations` |
| `PATCH /api/v1/organizations/current` | Update the current organization | `organizations` |
| `PUT /api/v1/organizations/current/email` | Update tenant SMTP and sender settings | `organizations` |
| `GET /api/v1/organizations/current/email/outbox` | List transactional email outbox records | `organizations` |
| `POST /api/v1/organizations/current/email/outbox/{outbox_id}/retry` | Retry a failed or stuck email delivery | `organizations` |
| `GET /api/v1/organizations/current/email/stats` | Summarize transactional email delivery | `organizations` |
| `GET /api/v1/organizations/current/invitations` | List organization invitations | `organizations` |
| `POST /api/v1/organizations/current/invitations` | Invite a user to the organization | `organizations` |
| `POST /api/v1/organizations/current/invitations/{invitation_id}/resend` | Resend a pending invitation with a fresh one-time token | `organizations` |
| `POST /api/v1/organizations/current/invitations/{invitation_id}/revoke` | Revoke a pending invitation | `organizations` |
| `GET /api/v1/organizations/current/members` | List organization members | `organizations` |
| `DELETE /api/v1/organizations/current/members/{membership_id}` | Remove a member from the organization | `organizations` |
| `PATCH /api/v1/organizations/current/members/{membership_id}` | Activate, suspend or revoke a membership | `organizations` |
| `POST /api/v1/organizations/current/members/{membership_id}/mfa-reset` | Reset a member's MFA after an authorized recovery procedure | `organizations` |
| `GET /api/v1/organizations/current/members/{membership_id}/permissions` | Read a member's effective permissions | `organizations` |
| `POST /api/v1/organizations/current/members/{membership_id}/roles` | Assign a role to a membership | `organizations` |
| `DELETE /api/v1/organizations/current/members/{membership_id}/roles/{role_id}` | Remove a role from a membership | `organizations` |
| `POST /api/v1/organizations/current/members/{membership_id}/unlock` | Unlock a member after failed login attempts | `organizations` |
| `GET /api/v1/permissions` | List permissions | `identity` |
| `POST /api/v1/permissions` | Create a permission (platform admin) | `identity` |
| `GET /api/v1/platform/organizations` | List organizations (platform administration only) | `platform` |
| `POST /api/v1/platform/organizations/{organization_id}/activate` | Activate a suspended organization | `platform` |
| `POST /api/v1/platform/organizations/{organization_id}/archive` | Archive an organization | `platform` |
| `GET /api/v1/platform/organizations/{organization_id}/history` | Read organization lifecycle history | `platform` |
| `POST /api/v1/platform/organizations/{organization_id}/reactivate` | Reactivate an archived organization | `platform` |
| `POST /api/v1/platform/organizations/{organization_id}/suspend` | Suspend an organization | `platform` |
| `GET /api/v1/production-lines` | List production lines | `industrial` |
| `GET /api/v1/production/dashboard` | Production KPIs, lines, machines, alerts and output trend | `production` |
| `GET /api/v1/production/machines` | Latest machine readings and data status | `production` |
| `GET /api/v1/production/health` | Tag freshness, quality and alert counters | `production` |
| `GET /api/v1/production/trends` | Production metric trends by hour, shift, day or week | `production` |
| `GET /api/v1/production/alerts` | List industrial alerts | `production` |
| `POST /api/v1/production/alerts/evaluate` | Evaluate threshold, ML, quality, stale and operational alerts | `production` |
| `GET /api/v1/production/alerts/rules` | List alert rules | `production` |
| `POST /api/v1/production/alerts/rules` | Create an alert rule | `production` |
| `PATCH /api/v1/production/alerts/rules/{rule_id}` | Update an alert rule | `production` |
| `DELETE /api/v1/production/alerts/rules/{rule_id}` | Delete an alert rule | `production` |
| `POST /api/v1/production/alerts/{alert_id}/acknowledge` | Acknowledge an alert | `production` |
| `POST /api/v1/production/alerts/{alert_id}/assign` | Assign an alert to an employee | `production` |
| `POST /api/v1/production/alerts/{alert_id}/resolve` | Resolve an alert | `production` |
| `POST /api/v1/production/alerts/{alert_id}/maintenance-task` | Create a linked maintenance task | `production` |
| `POST /api/v1/production/alerts/{alert_id}/link-investigation` | Link an existing Copilot investigation | `production` |
| `POST /api/v1/production/alerts/{alert_id}/investigate` | Create a Copilot investigation from an alert | `production` |
| `GET /api/v1/production/targets` | List production targets | `production` |
| `POST /api/v1/production/targets` | Create a production target | `production` |
| `DELETE /api/v1/production/targets/{target_id}` | Delete a production target | `production` |
| `GET /api/v1/production/downtime` | List downtime events | `production` |
| `POST /api/v1/production/downtime` | Record a downtime event | `production` |
| `GET /api/v1/production/reports` | List production reports | `production` |
| `POST /api/v1/production/reports` | Generate a production report | `production` |
| `GET /api/v1/production/reports/{report_id}` | Read a production report | `production` |
| `POST /api/v1/production-lines` | Create a production line | `industrial` |
| `GET /api/v1/recommendations` | List recommendations | `industrial` |
| `POST /api/v1/recommendations` | Create a recommendation | `industrial` |
| `PATCH /api/v1/recommendations/{recommendation_id}` | Update a recommendation | `industrial` |
| `GET /api/v1/roles` | List roles | `identity` |
| `POST /api/v1/roles` | Create a role (admin) | `identity` |
| `POST /api/v1/sensor-readings` | Record a sensor reading | `industrial` |
| `GET /api/v1/source-events` | List source events | `integrations` |
| `POST /api/v1/source-events` | Ingest a source event (idempotent) | `integrations` |
| `GET /api/v1/source-events/{event_id}` | Get a source event | `integrations` |
| `POST /api/v1/source-events/{event_id}/work-item` | Create a work item from a source event | `integrations` |
| `GET /api/v1/tasks` | List tasks | `work` |
| `POST /api/v1/tasks` | Create a business task | `work` |
| `DELETE /api/v1/tasks/{task_id}` | Soft delete a task | `work` |
| `GET /api/v1/tasks/{task_id}` | Get a task | `work` |
| `PATCH /api/v1/tasks/{task_id}` | Update a task | `work` |
| `GET /api/v1/tasks/{task_id}/ai-executions` | List AI executions for a task | `work` |
| `POST /api/v1/tasks/{task_id}/ai-executions` | Start an AI execution for a task | `work` |
| `POST /api/v1/tasks/{task_id}/approvals` | Request approval for a proposed action | `work` |
| `GET /api/v1/tasks/{task_id}/comments` | List task comments | `work` |
| `POST /api/v1/tasks/{task_id}/comments` | Add a task comment | `work` |
| `PATCH /api/v1/tasks/{task_id}/status` | Transition the AI task lifecycle | `work` |
| `GET /api/v1/users/{user_id}/roles` | List roles assigned to a user | `identity` |
| `POST /api/v1/users/{user_id}/roles` | Assign a role to a user (admin) | `identity` |
| `POST /api/v1/webhooks/{webhook_key}` | Receive a signed connector webhook | `webhooks` |
| `GET /api/v1/work-items` | List work items | `work` |
| `POST /api/v1/work-items` | Create a work item | `work` |
| `DELETE /api/v1/work-items/{work_item_id}` | Soft delete a work item | `work` |
| `GET /api/v1/work-items/{work_item_id}` | Get a work item | `work` |
| `PATCH /api/v1/work-items/{work_item_id}` | Update a work item | `work` |
| `GET /api/v1/workforce/overview` | Workforce counters, agents and pending approvals | `ai` |
| `GET /api/v1/workforce/agents` | List workforce agents | `ai` |
| `POST /api/v1/workforce/agents` | Create a bounded workforce agent | `ai` |
| `POST /api/v1/workforce/agents/defaults` | Install the default agent roster | `ai` |
| `GET /api/v1/workforce/agents/{agent_id}` | Read a workforce agent | `ai` |
| `PATCH /api/v1/workforce/agents/{agent_id}` | Update tools, permissions, limits or status | `ai` |
| `GET /api/v1/workforce/tools` | Read the closed tool catalogue | `ai` |
| `POST /api/v1/workforce/runs` | Understand, plan and execute a workforce run | `ai` |
| `GET /api/v1/workforce/runs` | List workforce executions | `ai` |
| `GET /api/v1/workforce/runs/{run_id}` | Read steps, evidence, approvals and audit | `ai` |
| `POST /api/v1/workforce/runs/{run_id}/cancel` | Cancel a workforce run | `ai` |
| `POST /api/v1/workforce/runs/{run_id}/resume` | Resume after an employee completes a step | `ai` |
| `POST /api/v1/workforce/runs/{run_id}/retry` | Retry failed workforce steps | `ai` |
| `GET /api/v1/workforce/approvals` | List workforce approvals | `ai` |
| `GET /api/v1/workforce/approvals/{approval_id}` | Read a workforce approval | `ai` |
| `POST /api/v1/workforce/approvals/{approval_id}/edit` | Edit unexecuted action parameters and version them | `approval` |
| `POST /api/v1/workforce/approvals/{approval_id}/revision` | Request a revision from the requester | `approval` |
| `POST /api/v1/workforce/approvals/{approval_id}/reassign` | Reassign the reviewer | `approval` |
| `POST /api/v1/workforce/approvals/{approval_id}/decision` | Approve or reject a workforce action | `approval` |
| `GET /api/v1/workflows` | List workflows | `ai` |
| `POST /api/v1/workflows` | Create a workflow | `ai` |
| `GET /api/v1/workflows/runs` | List workflow runs | `ai` |
| `POST /api/v1/workflows/runs/{run_id}/cancel` | Cancel a workflow run | `ai` |
| `POST /api/v1/workflows/runs/{run_id}/resume` | Resume a workflow after approval | `ai` |
| `POST /api/v1/workflows/{workflow_id}/runs` | Start a workflow run | `ai` |

## Organizational memory

| Method and path | Purpose | Permission |
| --- | --- | --- |
| `GET /api/v1/memory/search` | Search memory by keyword, semantic similarity or hybrid ranking | `memory.read` |
| `GET /api/v1/memory/records` | List visible memory records with filters and pagination | `memory.read` |
| `POST /api/v1/memory/records` | Create a memory record and index its chunks | `memory.write` |
| `GET /api/v1/memory/records/{record_id}` | Read a record with versions, feedback, chunks and learning events | `memory.read` |
| `PATCH /api/v1/memory/records/{record_id}` | Update a record and create a version snapshot | `memory.write` |
| `DELETE /api/v1/memory/records/{record_id}` | Soft-delete a memory record | `memory.write` |
| `POST /api/v1/memory/records/{record_id}/feedback` | Confirm, correct, mark outdated or flag incorrect | `memory.feedback` |
| `GET /api/v1/memory/records/{record_id}/feedback` | List feedback for a record | `memory.read` |
| `GET /api/v1/memory/records/{record_id}/versions` | List immutable version snapshots | `memory.read` |
| `GET /api/v1/memory/stats` | Read memory counts by verification status, type and source | `memory.read` |
| `POST /api/v1/memory/ingest/upload` | Extract and ingest an uploaded document | `memory.write` |
| `POST /api/v1/memory/ingest/document/{document_id}` | Ingest an existing document | `memory.write` |
| `POST /api/v1/memory/ingest/task/{task_id}` | Ingest a completed task result | `memory.write` |
| `POST /api/v1/memory/ingest/investigation/{investigation_id}` | Ingest a Copilot investigation | `memory.write` |
| `POST /api/v1/memory/ingest/workflow/{run_id}` | Ingest a workflow run outcome | `memory.write` |
| `POST /api/v1/memory/ingest/knowledge/{record_id}` | Ingest a knowledge record | `memory.write` |
| `POST /api/v1/memory/ingest/connected-record` | Ingest a record from a connected source | `memory.write` |
| `GET /api/v1/memory/learning/events` | List learning events | `memory.read` |
| `POST /api/v1/memory/learning/events` | Record an outcome or repeated pattern | `memory.feedback` |

Memory records are always scoped to the authenticated organization. Private records
are visible only to their owner; department records require a matching employee
department. Cross-tenant identifiers return `404`.

### Humisense Mini

`GET /api/v1/inbox/items` accepts `source_group=all|email|teams|slack|whatsapp|production|ai_workforce`.
The Mini summary and notification feed are read-only projections over the same
tenant-scoped inbox, notification and approval data. No Layer 14 migration is
required.

## AI Companion

| Method and path | Purpose | Permission |
| --- | --- | --- |
| `POST /api/v1/companion/conversations` | Create a private companion conversation | `copilot.use` |
| `GET /api/v1/companion/conversations` | List and search the caller's companion conversations | `copilot.read` |
| `GET /api/v1/companion/conversations/{id}` | Read messages, citations and context sections | `copilot.read` |
| `PATCH /api/v1/companion/conversations/{id}` | Rename a conversation or replace default context refs | `copilot.use` |
| `DELETE /api/v1/companion/conversations/{id}` | Soft-delete a companion conversation | `copilot.use` |
| `POST /api/v1/companion/conversations/{id}/messages` | Send a message and retrieve a grounded answer | `copilot.use` |
| `POST /api/v1/companion/conversations/{id}/handoff` | Create a task, report, workforce run, investigation or approval | `copilot.use` plus the source permission |

Context sources additionally enforce `work.read`, `industrial.read`,
`copilot.read` and `copilot.manage`. A missing permission returns `403`; a
cross-tenant or foreign conversation returns `404`.

## Operational tasks

| Task | Purpose | Suggested schedule |
| --- | --- | --- |
| `email-outbox` | Deliver queued transactional email | every minute |
| `connector-retry` | Retry due connector deliveries | every 10 minutes |
| `alert-evaluate` | Evaluate alert rules and enqueue notifications | every 15 minutes |
| `provider-health` | Test configured LLM providers | hourly |
| `ml-anomaly-scan` | Legacy statistical scan | every 30 minutes |
| `ml-training` | Execute queued Layer 06 training jobs in bounded batches | every minute or five minutes |
| `approval-expiry` | Expire stale approvals and close blocked workforce runs | hourly |
| `retention-run` | Apply enabled retention policies | daily |
| `db-check` | Verify database connectivity | every 5 minutes |
| `canary-sync` | Synchronize due Canary historian connections | every 5 minutes |
| `canary-live-poll` | Poll active Canary live-data contexts | every minute |
