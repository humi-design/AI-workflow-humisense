import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export type LlmProviderName = "openai" | "anthropic" | "groq" | "gemini";

export interface LlmProvider {
  id: string;
  provider: LlmProviderName;
  model: string;
  base_url: string | null;
  enabled: boolean;
  is_default: boolean;
  has_api_key: boolean;
  allowed_models: string[];
  max_output_tokens: number | null;
  temperature: number | null;
  timeout_seconds: number | null;
  retry_policy: Record<string, number>;
  input_cost_per_million: number;
  output_cost_per_million: number;
  monthly_token_limit: number | null;
  api_key_rotated_at: string | null;
  consecutive_failures: number;
  circuit_open_until: string | null;
  last_success_at: string | null;
  last_health_status: string | null;
  last_health_at: string | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface LlmUsageRow {
  provider: string;
  model: string;
  requests: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_micros: number;
  succeeded?: number;
  failed?: number;
  avg_duration_ms?: number;
}

export interface LlmModelInfo {
  name: string;
  default_model: string;
  supports_streaming: boolean;
  supports_structured_output: boolean;
  timeout_seconds: number;
  max_output_tokens: number | null;
  temperature: number | null;
}

export interface LlmModel {
  provider_config_id: string;
  provider: LlmProviderName;
  configured_model: string;
  allowed_models: string[];
  model_info: LlmModelInfo;
}

export type LlmOperationType =
  | "general_conversation"
  | "industrial_investigation"
  | "complex_reasoning"
  | "structured_extraction"
  | "task_planning"
  | "summarization"
  | "report_generation";

export interface LlmFallbackTarget {
  provider: LlmProviderName;
  model?: string | null;
}

export interface LlmRoutingPolicy {
  id: string;
  operation_type: LlmOperationType;
  provider: LlmProviderName;
  model: string | null;
  fallback_chain: LlmFallbackTarget[];
  allow_fallback: boolean;
  sensitive: boolean;
  enabled: boolean;
  max_output_tokens: number | null;
  temperature: number | null;
  timeout_seconds: number | null;
  created_by_user_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface LlmUsageEvent {
  id: string;
  provider: string;
  model: string;
  operation: string;
  request_type: string;
  user_id: string | null;
  duration_ms: number;
  attempt_count: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_micros: number | null;
  status: string;
  error_category: string | null;
  fallback_from_provider: string | null;
  provider_changed: boolean;
  created_at: string;
}

export interface AgentDefinition {
  id: string;
  key: string;
  name: string;
  description: string;
  provider: LlmProviderName | null;
  model: string | null;
  allowed_tools: string[];
  denied_tools: string[];
  enabled: boolean;
  max_steps: number;
  created_at: string;
}

export interface AgentRun {
  id: string;
  agent_id: string;
  status: string;
  input_text: string;
  output_text: string | null;
  error_code: string | null;
  error_message: string | null;
  trace_id: string;
  started_at: string | null;
  completed_at: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface AgentStep {
  id: string;
  step_number: number;
  tool: string;
  status: string;
  input_json: Record<string, unknown>;
  output_json: Record<string, unknown>;
  error_message: string | null;
  created_at: string;
}

export interface WorkflowDefinition {
  id: string;
  key: string;
  name: string;
  version: number;
  definition: { steps?: Array<Record<string, unknown>> };
  enabled: boolean;
  created_at: string;
}

export interface WorkflowRun {
  id: string;
  workflow_id: string;
  status: string;
  input_json: Record<string, unknown>;
  output_json: Record<string, unknown>;
  error_message: string | null;
  trace_id: string;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface MlModel {
  id: string;
  name: string;
  model_type: string;
  version: string;
  status: string;
  framework: string;
  feature_names?: string[];
  feature_list?: string[];
  parameters_json?: Record<string, unknown>;
  hyperparameters?: Record<string, unknown>;
  metrics_json?: Record<string, unknown>;
  evaluation_metrics?: Record<string, unknown>;
  training_window_start?: string | null;
  training_window_end?: string | null;
  training_row_count?: number;
  trained_at?: string | null;
  metadata_json?: Record<string, unknown>;
  deployment_status?: string;
  scope_type?: string;
  machine_id?: string | null;
  tag_id?: string | null;
  artifact_path?: string | null;
  artifact_checksum_sha256?: string | null;
  data_is_synthetic?: boolean;
  created_at: string;
}

export type MlSeverity = "informational" | "low" | "medium" | "high" | "critical";

export interface MlFinding {
  id: string;
  tenant_id: string;
  finding_type: string;
  severity: MlSeverity;
  status: string;
  machine_id: string | null;
  site: string | null;
  production_line_id: string | null;
  tag_id: string | null;
  sensor_name: string | null;
  score: number | null;
  evidence: Record<string, unknown>;
  model_name: string | null;
  model_version: string | null;
  detected_at: string | null;
  created_at: string;
  confidence_note: string;
  limitations: string;
  synthetic: boolean;
  dedupe_key: string;
  suppressed_count: number;
  acknowledged_at: string | null;
  resolved_at: string | null;
}

export interface MlFindingList {
  items: MlFinding[];
  total: number;
  limit: number;
  offset: number;
}

export interface MlOverview {
  machines_assessed: number;
  sensors_analyzed: number;
  active_models: number;
  open_findings: number;
  high_severity_findings: number;
  suppressed_findings: number;
  drift_alerts: number;
  last_analysis_at: string | null;
  synthetic_data_visible: boolean;
}

export interface MlAssessment {
  status: string;
  objective: string;
  datasets: Array<{
    tag_id: string;
    machine_id: string | null;
    sensor_name: string;
    unit: string | null;
    synthetic: boolean;
    assessment: {
      status: string;
      reason: string | null;
      reasons: string[];
      recommended_action: string | null;
      recommendations: string[];
      profile: Record<string, unknown>;
    };
    quality?: MlQualityReport;
  }>;
}

export interface MlQualityReport {
  status: string;
  issues: string[];
  limitations: string;
  profile: {
    observation_count: number;
    missing_percentage: number;
    duplicate_percentage: number;
    invalid_count: number;
    stuck: boolean;
    outlier_count: number;
    sampling_interval_seconds: number | null;
    variance: number | null;
    quality_counts: Record<string, number>;
  };
}

export interface MlForecastResult {
  status: string;
  method?: string;
  reason?: string;
  forecast: Array<{ timestamp: string; value: number }>;
  evaluation?: {
    chronological: boolean;
    metrics: Record<string, number>;
    baseline_metrics: Record<string, number>;
    accepted: boolean;
  };
  findings?: string[];
}

export interface MlTrainingJob {
  job_id: string;
  model_name: string;
  model_type: string;
  status: string;
  progress: number;
  result: Record<string, unknown>;
  error_message: string | null;
  created_at: string;
}

export interface MlDriftResult {
  status: string;
  drift: boolean;
  reason: string;
  psi?: number;
  ks_statistic?: number;
  ks_pvalue?: number;
  reference?: Record<string, number>;
  current?: Record<string, number>;
}

export interface MlPrediction {
  id: string;
  model_id: string;
  model_version: string;
  tag_id: string | null;
  input_window_start: string | null;
  input_window_end: string | null;
  input_row_count: number;
  prediction_json: Record<string, unknown>;
  score: number | null;
  confidence: number | null;
  validation_status: string;
  created_at: string;
}

export interface RetentionPolicy {
  id: string;
  data_class: string;
  retention_days: number;
  enabled: boolean;
  legal_hold: boolean;
  archive_before_delete: boolean;
  updated_at: string;
}

export interface RetentionRun {
  id: string;
  data_class: string;
  mode: string;
  status: string;
  cutoff: string | null;
  deleted_count: number;
  archived_count: number;
  details_json: Record<string, unknown>;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface AlertRule {
  id: string;
  key: string;
  name: string;
  condition_type: string;
  threshold: number | null;
  window_minutes: number;
  severity: string;
  channel: string;
  recipients: string[];
  enabled: boolean;
  last_triggered_at: string | null;
}

export interface AlertEvent {
  id: string;
  rule_id: string | null;
  severity: string;
  title: string;
  body: string | null;
  status: string;
  triggered_at: string;
  acknowledged_at: string | null;
}

export interface CompletionResponse {
  provider: string;
  model: string;
  content: string;
  usage: { prompt_tokens: number; completion_tokens: number; total_tokens: number };
  cost_micros: number;
  finish_reason: string | null;
}

export async function complete(
  messages: Array<{ role: "system" | "user" | "assistant"; content: string }>,
  options?: { model?: string; temperature?: number; max_tokens?: number },
): Promise<CompletionResponse> {
  return apiFetch<CompletionResponse>("/ai/complete", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ messages, ...options }),
  });
}

export async function fetchProviders(): Promise<LlmProvider[]> {
  return apiFetch<LlmProvider[]>("/ai/providers", { headers: getAuthHeaders() });
}

export async function createProvider(input: {
  provider: LlmProviderName;
  model: string;
  api_key?: string;
  is_default?: boolean;
  monthly_token_limit?: number;
  input_cost_per_million?: number;
  output_cost_per_million?: number;
  allowed_models?: string[];
  max_output_tokens?: number;
  temperature?: number;
  timeout_seconds?: number;
  retry_policy?: Record<string, number>;
}): Promise<LlmProvider> {
  return apiFetch<LlmProvider>("/ai/providers", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function updateProvider(
  id: string,
  input: Record<string, unknown>,
): Promise<LlmProvider> {
  return apiFetch<LlmProvider>(`/ai/providers/${id}`, {
    method: "PATCH",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function deleteProvider(id: string): Promise<void> {
  await apiFetch<null>(`/ai/providers/${id}`, {
    method: "DELETE",
    headers: getAuthHeaders(),
  });
}

export async function testProvider(id: string): Promise<LlmProvider> {
  return apiFetch<LlmProvider>(`/ai/providers/${id}/test`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function rotateProviderKey(id: string, apiKey: string): Promise<LlmProvider> {
  return apiFetch<LlmProvider>(`/ai/providers/${id}/rotate-key`, {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ api_key: apiKey }),
  });
}

export async function fetchModels(): Promise<LlmModel[]> {
  return apiFetch<LlmModel[]>("/ai/models", { headers: getAuthHeaders() });
}

export async function fetchRoutingPolicies(): Promise<LlmRoutingPolicy[]> {
  return apiFetch<LlmRoutingPolicy[]>("/ai/routing-policies", { headers: getAuthHeaders() });
}

export async function createRoutingPolicy(input: {
  operation_type: LlmOperationType;
  provider: LlmProviderName;
  model?: string;
  fallback_chain?: LlmFallbackTarget[];
  allow_fallback?: boolean;
  sensitive?: boolean;
  max_output_tokens?: number;
  temperature?: number;
  timeout_seconds?: number;
}): Promise<LlmRoutingPolicy> {
  return apiFetch<LlmRoutingPolicy>("/ai/routing-policies", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function updateRoutingPolicy(
  id: string,
  input: Record<string, unknown>,
): Promise<LlmRoutingPolicy> {
  return apiFetch<LlmRoutingPolicy>(`/ai/routing-policies/${id}`, {
    method: "PATCH",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function deleteRoutingPolicy(id: string): Promise<void> {
  await apiFetch<null>(`/ai/routing-policies/${id}`, {
    method: "DELETE",
    headers: getAuthHeaders(),
  });
}

export async function fetchUsage(days = 30): Promise<LlmUsageRow[]> {
  return apiFetch<LlmUsageRow[]>(`/ai/usage?days=${days}`, { headers: getAuthHeaders() });
}

export async function fetchUsageEvents(days = 30, limit = 100): Promise<LlmUsageEvent[]> {
  return apiFetch<LlmUsageEvent[]>(`/ai/usage/events?days=${days}&limit=${limit}`, {
    headers: getAuthHeaders(),
  });
}

export async function fetchAgents(): Promise<AgentDefinition[]> {
  return apiFetch<AgentDefinition[]>("/agents", { headers: getAuthHeaders() });
}

export async function createAgent(input: {
  key: string;
  name: string;
  description?: string;
  system_prompt: string;
  allowed_tools: string[];
  provider?: LlmProviderName;
  model?: string;
}): Promise<AgentDefinition> {
  return apiFetch<AgentDefinition>("/agents", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function runAgent(
  id: string,
  input: { input_text: string; task_id?: string; tool_calls?: Array<Record<string, unknown>> },
): Promise<AgentRun> {
  return apiFetch<AgentRun>(`/agents/${id}/runs`, {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function fetchAgentRuns(): Promise<AgentRun[]> {
  return apiFetch<AgentRun[]>("/agents/runs", { headers: getAuthHeaders() });
}

export async function fetchAgentSteps(runId: string): Promise<AgentStep[]> {
  return apiFetch<AgentStep[]>(`/agents/runs/${runId}/steps`, { headers: getAuthHeaders() });
}

export async function cancelAgentRun(runId: string): Promise<AgentRun> {
  return apiFetch<AgentRun>(`/agents/runs/${runId}/cancel`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function fetchWorkflows(): Promise<WorkflowDefinition[]> {
  return apiFetch<WorkflowDefinition[]>("/workflows", { headers: getAuthHeaders() });
}

export async function fetchWorkflowRuns(): Promise<WorkflowRun[]> {
  return apiFetch<WorkflowRun[]>("/workflows/runs", { headers: getAuthHeaders() });
}

export async function startWorkflow(id: string, input: Record<string, unknown>): Promise<WorkflowRun> {
  return apiFetch<WorkflowRun>(`/workflows/${id}/runs`, {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ input }),
  });
}

export async function fetchMlModels(): Promise<MlModel[]> {
  return apiFetch<MlModel[]>("/ml/models", { headers: getAuthHeaders() });
}

export async function trainMlModel(input: {
  name: string;
  tag_id: string;
  model_type: string;
  window_days: number;
}): Promise<MlModel> {
  return apiFetch<MlModel>("/ml/models/train", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function fetchMlOverview(): Promise<MlOverview> {
  return apiFetch<MlOverview>("/ml/overview", { headers: getAuthHeaders() });
}

export async function fetchMlHealth(): Promise<Record<string, unknown>> {
  return apiFetch<Record<string, unknown>>("/ml/health", { headers: getAuthHeaders() });
}

export async function fetchMlFindings(params?: {
  machine_id?: string;
  finding_type?: string;
  severity?: string;
  status?: string;
  limit?: number;
  offset?: number;
}): Promise<MlFindingList> {
  const query = new URLSearchParams();
  Object.entries(params ?? {}).forEach(([key, value]) => {
    if (value !== undefined && value !== "") query.set(key, String(value));
  });
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return apiFetch<MlFindingList>(`/ml/findings${suffix}`, { headers: getAuthHeaders() });
}

export async function assessMlData(input: {
  machine_id?: string;
  tag_id?: string;
  start?: string;
  end?: string;
  objective?: string;
}): Promise<MlAssessment> {
  return apiFetch<MlAssessment>("/ml/assessment", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function fetchMlMethodRecommendations(input: {
  machine_id?: string;
  tag_id?: string;
  objective?: string;
  labelled_rows?: number;
  positive_labels?: number;
  negative_labels?: number;
  existing_model?: boolean;
}): Promise<{ status: string; recommendations: Array<Record<string, unknown>> }> {
  return apiFetch("/ml/method-recommendations", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function fetchMlDataQuality(
  machineId: string,
): Promise<{ machine_id: string; items: MlQualityReport[] }> {
  return apiFetch(`/ml/data-quality/${encodeURIComponent(machineId)}`, {
    headers: getAuthHeaders(),
  });
}

export async function runMlAnomaly(input: {
  machine_id?: string;
  tag_id?: string;
  method?: string;
  model_name?: string;
  start?: string;
  end?: string;
}): Promise<Record<string, unknown>> {
  return apiFetch("/ml/inference/anomaly", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function runMlForecast(input: {
  machine_id?: string;
  tag_id?: string;
  model_name?: string;
  horizon?: number;
}): Promise<MlForecastResult> {
  return apiFetch("/ml/inference/forecast", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function runMlProduction(input: {
  machine_id?: string;
}): Promise<Record<string, unknown>> {
  return apiFetch("/ml/inference/production", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function runMlClassification(input: {
  machine_id?: string;
  tag_id?: string;
  model_name?: string;
}): Promise<Record<string, unknown>> {
  return apiFetch("/ml/inference/classify", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function submitMlFeedback(
  findingId: string,
  feedback: "useful" | "false_alarm" | "already_known" | "requires_investigation" | "resolved",
  comment?: string,
): Promise<Record<string, unknown>> {
  return apiFetch(`/ml/findings/${findingId}/feedback`, {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ feedback, comment }),
  });
}

export async function acknowledgeMlFinding(findingId: string): Promise<MlFinding> {
  return apiFetch<MlFinding>(`/ml/findings/${findingId}/acknowledge`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function resolveMlFinding(findingId: string): Promise<MlFinding> {
  return apiFetch<MlFinding>(`/ml/findings/${findingId}/resolve`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function fetchMlVersions(modelName: string): Promise<MlModel[]> {
  return apiFetch<MlModel[]>(`/ml/models/${encodeURIComponent(modelName)}/versions`, {
    headers: getAuthHeaders(),
  });
}

export async function trainMlVersion(
  modelName: string,
  input: {
    model_type: string;
    machine_id?: string;
    tag_id?: string;
    window_days?: number;
    labelled_rows?: number;
    positive_labels?: number;
    negative_labels?: number;
  },
): Promise<MlTrainingJob> {
  return apiFetch<MlTrainingJob>(`/ml/models/${encodeURIComponent(modelName)}/train`, {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function fetchMlTrainingJob(jobId: string): Promise<MlTrainingJob> {
  return apiFetch<MlTrainingJob>(`/ml/training-jobs/${jobId}`, { headers: getAuthHeaders() });
}

export async function promoteMlVersion(
  modelName: string,
  version: string,
  target: "shadow" | "active",
): Promise<MlModel> {
  return apiFetch<MlModel>(
    `/ml/models/${encodeURIComponent(modelName)}/versions/${encodeURIComponent(version)}/promote`,
    {
      method: "POST",
      headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
      body: JSON.stringify({ target_status: target }),
    },
  );
}

export async function rollbackMlVersion(modelName: string, version: string): Promise<MlModel> {
  return apiFetch<MlModel>(
    `/ml/models/${encodeURIComponent(modelName)}/versions/${encodeURIComponent(version)}/rollback`,
    { method: "POST", headers: getAuthHeaders() },
  );
}

export async function fetchMlDrift(
  machineId: string,
  tagId?: string,
  referenceDays = 7,
): Promise<MlDriftResult> {
  const query = new URLSearchParams({ reference_days: String(referenceDays) });
  if (tagId) query.set("tag_id", tagId);
  return apiFetch<MlDriftResult>(`/ml/drift/${encodeURIComponent(machineId)}?${query.toString()}`, {
    headers: getAuthHeaders(),
  });
}

export async function fetchMlFeedbackSummary(): Promise<{
  items: Array<{ feedback: string; count: number }>;
  total: number;
}> {
  return apiFetch("/ml/feedback/summary", { headers: getAuthHeaders() });
}

export async function predictMl(
  modelId: string,
  input: { values: number[]; tag_id?: string },
): Promise<MlPrediction> {
  return apiFetch<MlPrediction>(`/ml/models/${modelId}/predict`, {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function fetchMlPredictions(): Promise<MlPrediction[]> {
  return apiFetch<MlPrediction[]>("/ml/predictions", { headers: getAuthHeaders() });
}

export async function fetchRetentionPolicies(): Promise<RetentionPolicy[]> {
  return apiFetch<RetentionPolicy[]>("/operations/retention/policies", { headers: getAuthHeaders() });
}

export async function upsertRetentionPolicy(input: {
  data_class: string;
  retention_days: number;
  enabled?: boolean;
  legal_hold?: boolean;
  archive_before_delete?: boolean;
}): Promise<RetentionPolicy> {
  return apiFetch<RetentionPolicy>("/operations/retention/policies", {
    method: "PUT",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function executeRetention(
  dataClass: string,
  dryRun: boolean,
): Promise<RetentionRun> {
  return apiFetch<RetentionRun>(`/operations/retention/execute?data_class=${encodeURIComponent(dataClass)}`, {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ dry_run: dryRun, limit: 1000 }),
  });
}

export async function fetchAlertRules(): Promise<AlertRule[]> {
  return apiFetch<AlertRule[]>("/operations/alerts/rules", { headers: getAuthHeaders() });
}

export async function fetchAlertEvents(): Promise<AlertEvent[]> {
  return apiFetch<AlertEvent[]>("/operations/alerts/events", { headers: getAuthHeaders() });
}

export async function createAlertRule(input: Record<string, unknown>): Promise<{ id: string }> {
  return apiFetch<{ id: string }>("/operations/alerts/rules", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function acknowledgeAlert(id: string): Promise<void> {
  await apiFetch<null>(`/operations/alerts/events/${id}/acknowledge`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}
