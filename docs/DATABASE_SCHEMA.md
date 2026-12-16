# Database schema

Generated from SQLAlchemy metadata on 2026-12-16. The source of truth is `backend/app/models` and Alembic migrations.

Tables: **84 business tables** plus `alembic_version` managed by Alembic.

| Table | Primary key | Tenant column | Important columns |
|---|---|---|---|
| `ai_executions` | `id` | `organization_id` | `task_id`, `provider`, `model`, `execution_type`, `status`, `attempt`, `input_summary`, `output_summary` |
| `anomalies` | `id` | `organization_id` | `tag_id`, `machine_id`, `sensor_reading_id`, `assigned_employee_id`, `anomaly_type`, `severity`, `priority`, `score`, `detected_at`, `status` |
| `approvals` | `id` | `organization_id` | `task_id`, `ai_execution_id`, `requested_by_user_id`, `decided_by_user_id`, `proposed_action`, `target_type`, `target_id`, `change_summary` |
| `audit_events` | `id` | `organization_id` | `actor_user_id`, `actor_type`, `action`, `entity_type`, `entity_id`, `before`, `after`, `ip_address` |
| `auth_sessions` | `id` | `organization_id` | `user_id`, `family_id`, `refresh_token_hash`, `status`, `expires_at`, `last_used_at`, `revoked_at`, `revoked_reason` |
| `connected_accounts` | `id` | `organization_id` | `connector_id`, `external_account_id`, `display_name`, `account_type`, `status`, `scopes`, `last_synced_at`, `metadata_json` |
| `connector_deliveries` | `id` | `organization_id` | `connector_id`, `run_id`, `delivery_key`, `source`, `source_record_id`, `event_type`, `checksum`, `payload` |
| `connector_quarantines` | `id` | `organization_id` | `connector_id`, `delivery_id`, `run_id`, `error_code`, `error_message`, `payload`, `attempts`, `status` |
| `connector_runs` | `id` | `organization_id` | `connector_id`, `run_type`, `status`, `started_at`, `completed_at`, `records_received`, `records_valid`, `records_ingested` |
| `connectors` | `id` | `organization_id` | `name`, `connector_type`, `status`, `description`, `config`, `credentials_ref`, `credentials_encrypted`, `webhook_key` |
| `conversations` | `id` | `organization_id` | `created_by_user_id`, `employee_id`, `task_id`, `title`, `channel`, `status`, `last_message_at`, `metadata_json` |
| `departments` | `id` | `organization_id` | `name`, `code`, `description`, `parent_department_id`, `is_active` |
| `inbox_comments` | `id` | `organization_id` | `item_type`, `item_id`, `author_user_id`, `body`, `metadata_json` |
| `documents` | `id` | `organization_id` | `work_item_id`, `task_id`, `title`, `document_type`, `source`, `source_record_id`, `mime_type`, `storage_key` |
| `email_delivery_logs` | `id` | `—` | `outbox_id`, `attempt`, `status`, `provider`, `error`, `provider_message_id` |
| `email_outbox` | `id` | `organization_id` | `user_id`, `recipient_email`, `template`, `subject`, `context_encrypted`, `idempotency_key`, `status`, `attempts` |
| `email_verification_tokens` | `id` | `organization_id` | `user_id`, `action`, `email`, `token_hash`, `expires_at`, `verified_at` |
| `employees` | `id` | `organization_id` | `user_id`, `department_id`, `manager_employee_id`, `employee_number`, `first_name`, `last_name`, `email`, `job_title` |
| `industrial_tags` | `id` | `organization_id` | `machine_id`, `production_line_id`, `tag_key`, `name`, `description`, `data_type`, `unit`, `sampling_interval_seconds` |
| `knowledge_records` | `id` | `organization_id` | `document_id`, `work_item_id`, `task_id`, `title`, `content`, `summary`, `knowledge_type`, `source` |
| `machines` | `id` | `organization_id` | `production_line_id`, `code`, `name`, `machine_type`, `status`, `manufacturer`, `model_number`, `serial_number` |
| `messages` | `id` | `organization_id` | `conversation_id`, `sender_user_id`, `sender_employee_id`, `sequence`, `role`, `content`, `token_count`, `metadata_json` |
| `mfa_recovery_codes` | `id` | `—` | `user_id`, `code_hash`, `used_at` |
| `notifications` | `id` | `organization_id` | `recipient_user_id`, `notification_type`, `title`, `body`, `entity_type`, `entity_id`, `status`, `read_at` |
| `organization_invitations` | `id` | `organization_id` | `email`, `role_id`, `token_hash`, `status`, `expires_at`, `invited_by_user_id`, `accepted_by_user_id`, `accepted_at` |
| `organization_lifecycle_events` | `id` | `organization_id` | `actor_user_id`, `action`, `from_status`, `to_status`, `reason` |
| `organization_memberships` | `id` | `organization_id` | `user_id`, `status`, `joined_at`, `invited_by_user_id`, `metadata_json` |
| `organizations` | `id` | `—` | `name`, `slug`, `is_active`, `status`, `archived_at`, `mfa_required`, `brand_name`, `brand_primary_color` |
| `password_reset_tokens` | `id` | `organization_id` | `user_id`, `action`, `token_hash`, `expires_at`, `used_at`, `requested_ip` |
| `permissions` | `id` | `—` | `code`, `name`, `description`, `category` |
| `production_lines` | `id` | `organization_id` | `code`, `name`, `site`, `description`, `status`, `is_active`, `metadata_json` |
| `rate_limit_buckets` | `id` | `—` | `action`, `key_hash`, `window_start`, `count`, `blocked_until` |
| `recommendations` | `id` | `organization_id` | `anomaly_id`, `machine_id`, `work_item_id`, `ai_execution_id`, `accepted_by_user_id`, `title`, `description`, `recommendation_type` |
| `revoked_access_tokens` | `jti` | `organization_id` | `jti`, `user_id`, `session_id`, `expires_at`, `revoked_at`, `reason` |
| `role_permissions` | `role_id, permission_id` | `—` | `role_id`, `permission_id` |
| `roles` | `id` | `organization_id` | `name`, `slug`, `description`, `is_system` |
| `security_events` | `id` | `organization_id` | `user_id`, `event_type`, `severity`, `ip_address`, `user_agent`, `metadata_json`, `dedupe_key`, `alerted_at` |
| `canary_assets` | `id` | `organization_id` | `connector_id`, `view_name`, `asset_type`, `instance_path`, `tags`, `machine_id`, `production_line_id` |
| `canary_tags` | `id` | `organization_id` | `connector_id`, `source_tag_id`, `name`, `properties`, `machine_id`, `production_line_id`, `is_selected`, `monitoring_enabled`, `last_quality_category`, `last_freshness` |
| `canary_sync_states` | `id` | `organization_id` | `connector_id`, `enabled`, `paused`, `status`, `checkpoint`, `lock_token`, `last_attempt_at`, `last_success_at` |
| `canary_health_records` | `id` | `organization_id` | `connector_id`, `status`, `authenticated`, `views_reachable`, `licensed`, `latency_ms`, `checked_at` |
| `canary_live_sessions` | `id` | `organization_id` | `connector_id`, `tags`, `mode`, `token_encrypted`, `continuation`, `expires_at` |
| `canary_mapping_events` | `id` | `organization_id` | `connector_id`, `canary_tag_id`, previous/new machine and line, `source`, `actor_user_id` |
| `sensor_readings` | `id` | `organization_id` | `tag_id`, `value_float`, `value_text`, `value_json`, `quality`, `recorded_at`, `ingested_at`, `metadata_json` |
| `source_events` | `id` | `organization_id` | `connector_id`, `connected_account_id`, `source`, `source_record_id`, `event_type`, `occurred_at`, `payload`, `checksum` |
| `tasks` | `id` | `organization_id` | `parent_task_id`, `assigned_employee_id`, `created_by_user_id`, `title`, `description`, `status`, `priority`, `category` |
| `user_mfa` | `id` | `—` | `user_id`, `secret_encrypted`, `enabled`, `enabled_at`, `last_used_at` |
| `user_roles` | `user_id, role_id` | `organization_id` | `user_id`, `role_id` |
| `users` | `id` | `organization_id` | `email`, `hashed_password`, `full_name`, `is_active`, `is_superuser`, `email_verified_at`, `last_login_at`, `last_login_ip` |
| `webauthn_challenges` | `id` | `organization_id` | `user_id`, `challenge`, `purpose`, `expires_at`, `consumed_at` |
| `webauthn_credentials` | `id` | `—` | `user_id`, `credential_id`, `public_key`, `sign_count`, `transports`, `name`, `aaguid`, `last_used_at` |
| `work_items` | `id` | `organization_id` | `source`, `source_record_id`, `source_event_id`, `created_by_user_id`, `title`, `description`, `sender_name`, `sender_email`, `assigned_employee_id`, `priority`, `status`, `due_at`, `task_id`, `resolved_at`, `resolved_by_user_id` |

## Layer 06 ML intelligence tables

| Table | Purpose |
| --- | --- |
| `ml_cleaned_readings` | Cleaned value provenance for quality repairs |
| `ml_feature_definitions` | Versioned feature definitions |
| `ml_models` | Versioned, organization-scoped registry with scope, metrics, artifact path/checksum and lifecycle status |
| `ml_model_evaluations` | Chronological backtests, baseline metrics and pass/fail evidence |
| `ml_model_reference_distributions` | Reference distributions for drift comparison |
| `ml_training_jobs` | Queued/running/completed training jobs |
| `ml_inference_log` | Request id, feature schema/hash, output, score, latency and status |
| `ml_data_quality_reports` | Missing/duplicate/stuck/outlier quality evidence per sensor |
| `ml_findings` | Structured findings with evidence, confidence, limitations and lifecycle |
| `ml_finding_feedback` | Human feedback values and comments |
| `ml_suppressed_findings` | Dedupe/cooldown suppression counters |
| `ml_method_recommendations` | Method eligibility decisions and reasons |

All tables carry `organization_id`. `ml_models` is unique on
`(organization_id, name, version)`. The latest migration is
`305df85840d1` (Layer 13 production intelligence).

## Layer 11 LLM gateway storage

`llm_provider_configs` gains model allow-lists, output/temperature/timeout
defaults, retry policy, key-rotation timestamp, health and circuit-breaker
state. `llm_usage_events` gains request type, user, duration, attempt count,
error category and fallback attribution. A new tenant table holds routing:

| Table | Purpose |
| --- | --- |
| `llm_routing_policies` | One operation-type policy per organization with primary provider/model, optional fallback chain, sensitivity and fallback opt-in |

The unique key is `(organization_id, operation_type)`. Provider credentials
remain encrypted and are never returned by a schema.

## Layer 12 organizational memory storage

| Table | Purpose |
| --- | --- |
| `memory_records` | Canonical memory, verification state, access scope, content hash, duplicate link and retention |
| `memory_chunks` | Retrieval chunks with embedding payload, model, section and source reference |
| `memory_versions` | Immutable snapshots for creates, updates and corrections |
| `memory_feedback` | Append-only confirm, correct, outdated, incorrect and missing-context feedback |
| `memory_learning_events` | Outcome and repeated-pattern events linked to records |

`memory_records` is unique on `(organization_id, content_hash)` for duplicate
detection and on `(organization_id, source, source_id)` for source idempotency.
Search excludes `duplicate_of_id` rows and expired retention rows.

## Layer 13 production intelligence storage

| Table | Purpose |
| --- | --- |
| `production_targets` | Explicit line or machine target for a metric and period |
| `downtime_events` | Downtime start/end, reason, reliability, source and machine/line scope |
| `industrial_alerts` | Deduplicated threshold, ML, quality, stale and operational alerts |
| `industrial_alert_rules` | Enabled threshold, range, change and data-quality rules |
| `production_reports` | Generated report payload, period, scope, status and evidence metadata |

`industrial_alerts` is unique on `(organization_id, dedupe_key)`.
`production_reports` and `production_targets` carry optional line and machine
scope; every service call validates those IDs inside the caller's organization.
The Layer 13 downgrade drops the tables directly because MySQL refuses to drop
an index that backs a foreign key.

## Conventions

- UUID strings are stored as `CHAR(36)`.
- All business tables carry `organization_id` except global identity tables.
- Timestamps are database-generated UTC values.
- Soft deletion uses `deleted_at` where history must be preserved.
- Financial values must use `DECIMAL`, never floating point.
- JSON is reserved for variable payloads, not core relational fields.


## Layer 10 AI Companion storage

The companion reuses existing collaboration tables; it adds no migration.

| Table | Companion use |
| --- | --- |
| `conversations` | One private thread per user; `metadata_json.surface = "companion"`, `context_refs`, `retention_days` and last context sections |
| `messages` | User and assistant turns; assistant metadata stores citations, context sections, warnings, provider/model and `used_llm` |
| `tasks` | Handoff target for `task`, `report` and `approval` requests |
| `approvals` | Handoff target for approval requests; normal separation-of-duties rules apply |
| `copilot_investigations` | Handoff target for investigation requests |
| `agent_runs` | Handoff target for workforce requests |

Retention data class `companion_conversations` deletes only conversations whose
metadata surface is `companion`, plus their messages.
