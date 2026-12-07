import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export type LlmProviderName = "openai" | "anthropic" | "groq";

export interface LlmProvider {
  id: string;
  provider: LlmProviderName;
  model: string;
  base_url: string | null;
  enabled: boolean;
  is_default: boolean;
  has_api_key: boolean;
  input_cost_per_million: number;
  output_cost_per_million: number;
  monthly_token_limit: number | null;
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
  feature_names: string[];
  parameters_json: Record<string, unknown>;
  metrics_json: Record<string, unknown>;
  training_window_start: string | null;
  training_window_end: string | null;
  training_row_count: number;
  trained_at: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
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

export async function fetchUsage(days = 30): Promise<LlmUsageRow[]> {
  return apiFetch<LlmUsageRow[]>(`/ai/usage?days=${days}`, { headers: getAuthHeaders() });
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
