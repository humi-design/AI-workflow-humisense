import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export type CopilotActionType =
  | "maintenance_request"
  | "inspection_request"
  | "work_order"
  | "shift_handover"
  | "incident_report"
  | "production_issue_summary"
  | "quality_investigation"
  | "email_draft"
  | "teams_message"
  | "task_assignment"
  | "escalation";

export type CopilotActionStatus =
  | "draft"
  | "pending_approval"
  | "approved"
  | "rejected"
  | "executing"
  | "completed"
  | "failed"
  | "cancelled"
  | "expired";

export interface CopilotEvidence {
  evidence_id: string;
  source_type: string;
  source_id: string | null;
  evidence_category: string;
  timestamp: string | null;
  observed_value: number | null;
  observed_text: string | null;
  unit: string | null;
  quality: string | null;
  provenance: Record<string, unknown>;
  details: Record<string, unknown>;
  synthetic: boolean;
  limitations: string;
}

export interface CopilotFact {
  statement: string;
  evidence_ids: string[];
  value?: number | null;
  unit?: string | null;
  timestamp?: string | null;
}

export interface CopilotRecommendation {
  id: string;
  investigation_id: string;
  title: string;
  description: string;
  reason: string;
  evidence_ids: string[];
  priority: string;
  confidence_note: string;
  required_permission: string | null;
  suggested_owner: string | null;
  approval_required: boolean;
  status: string;
  created_at: string;
}

export interface CopilotInvestigation {
  id: string;
  organization_id: string;
  user_id: string;
  conversation_id: string | null;
  asset_id: string | null;
  production_line_id: string | null;
  question: string;
  intent: Record<string, unknown>;
  status: string;
  time_start: string | null;
  time_end: string | null;
  summary: string;
  observed_facts: CopilotFact[];
  calculations: Record<string, unknown>;
  ml_findings: Array<Record<string, unknown>>;
  hypotheses: Array<{ statement: string; confidence: string; evidence_ids: string[]; limitations?: string }>;
  unknowns: string[];
  limitations: string[];
  recommended_checks: Array<{ check: string; reason: string; evidence_ids: string[] }>;
  recommendations: CopilotRecommendation[];
  evidence: CopilotEvidence[];
  sources: Array<Record<string, unknown>>;
  suggested_action: Record<string, unknown> | null;
  confidence: string;
  synthetic: boolean;
  model_provider: string | null;
  model_name: string | null;
  created_at: string;
}

export interface CopilotConversation {
  id: string;
  organization_id: string;
  created_by_user_id: string | null;
  employee_id: string | null;
  task_id: string | null;
  title: string;
  channel: string;
  status: string;
  last_message_at: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface CopilotMessage {
  id: string;
  organization_id: string;
  conversation_id: string;
  sender_user_id: string | null;
  sender_employee_id: string | null;
  sequence: number;
  role: string;
  content: string;
  token_count: number | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface CopilotConversationDetail extends CopilotConversation {
  messages: CopilotMessage[];
  investigations: CopilotInvestigation[];
}

export interface CopilotMessageResponse {
  conversation: CopilotConversation;
  user_message: CopilotMessage;
  assistant_message: CopilotMessage;
  investigation: CopilotInvestigation;
}

export interface CopilotAction {
  id: string;
  organization_id: string;
  conversation_id: string | null;
  investigation_id: string | null;
  created_by_user_id: string;
  action_type: CopilotActionType;
  title: string;
  description: string;
  payload: Record<string, unknown>;
  status: CopilotActionStatus;
  priority: "low" | "normal" | "high" | "urgent";
  assigned_to_user_id: string | null;
  assigned_team: string | null;
  content_hash: string;
  task_id: string | null;
  approval_id: string | null;
  approved_by_user_id: string | null;
  approved_at: string | null;
  rejected_at: string | null;
  rejection_reason: string | null;
  execution_result: Record<string, unknown> | null;
  executed_at: string | null;
  expires_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CopilotContext {
  assets: Array<{
    id: string;
    code: string;
    name: string;
    machine_type: string;
    status: string;
    production_line_id: string | null;
    production_line_code: string | null;
  }>;
  production_lines: Array<{ id: string; code: string; name: string; site: string | null }>;
  sources: Array<{ source: string; count: number; status: string; table: string }>;
  capabilities: {
    action_types: string[];
    supported_internal_types: string[];
    unsupported_external_types: string[];
    max_window_days: number;
    shift_hours: number;
    requires_approval: boolean;
  };
  llm_configured: boolean;
  synthetic_data_present: boolean;
}

export interface CopilotKnowledge {
  id: string;
  title: string;
  document_type: string;
  mime_type: string | null;
  size_bytes: number | null;
  status: string;
  asset_id: string | null;
  source_page: number | null;
  extraction_status: string | null;
  searchable: boolean;
  created_at: string;
  updated_at: string;
}

const jsonHeaders = () => ({ "Content-Type": "application/json", ...getAuthHeaders() });

export function fetchCopilotContext(): Promise<CopilotContext> {
  return apiFetch<CopilotContext>("/copilot/context", { headers: getAuthHeaders() });
}

export function fetchCopilotConversations(): Promise<CopilotConversation[]> {
  return apiFetch<CopilotConversation[]>("/copilot/conversations", { headers: getAuthHeaders() });
}

export function createCopilotConversation(payload: {
  title?: string;
  asset_id?: string;
  production_line_id?: string;
}): Promise<CopilotConversation> {
  return apiFetch<CopilotConversation>("/copilot/conversations", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(payload),
  });
}

export function fetchCopilotConversation(id: string): Promise<CopilotConversationDetail> {
  return apiFetch<CopilotConversationDetail>(`/copilot/conversations/${id}`, {
    headers: getAuthHeaders(),
  });
}

export function sendCopilotMessage(
  conversationId: string,
  payload: {
    content: string;
    asset_id?: string;
    production_line_id?: string;
    time_start?: string;
    time_end?: string;
  },
): Promise<CopilotMessageResponse> {
  return apiFetch<CopilotMessageResponse>(
    `/copilot/conversations/${conversationId}/messages`,
    { method: "POST", headers: jsonHeaders(), body: JSON.stringify(payload), timeoutMs: 120_000 },
  );
}

export function investigate(payload: {
  question: string;
  conversation_id?: string;
  asset_id?: string;
  production_line_id?: string;
  time_start?: string;
  time_end?: string;
}): Promise<CopilotInvestigation> {
  return apiFetch<CopilotInvestigation>("/copilot/investigations", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(payload),
    timeoutMs: 120_000,
  });
}

export function fetchCopilotActions(status?: string): Promise<CopilotAction[]> {
  const search = new URLSearchParams({ limit: "100" });
  if (status) search.set("status", status);
  return apiFetch<CopilotAction[]>(`/copilot/actions?${search.toString()}`, {
    headers: getAuthHeaders(),
  });
}

export function createCopilotAction(payload: {
  action_type: CopilotActionType;
  title: string;
  description: string;
  payload?: Record<string, unknown>;
  priority?: string;
  assigned_team?: string;
  conversation_id?: string;
  investigation_id?: string;
}): Promise<CopilotAction> {
  return apiFetch<CopilotAction>("/copilot/actions", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(payload),
  });
}

export function submitCopilotAction(id: string): Promise<CopilotAction> {
  return apiFetch<CopilotAction>(`/copilot/actions/${id}/submit`, {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify({}),
  });
}

export function approveCopilotAction(
  id: string,
  payload: { approve: boolean; note?: string },
): Promise<CopilotAction> {
  return apiFetch<CopilotAction>(`/copilot/actions/${id}/approve`, {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(payload),
  });
}

export function executeCopilotAction(id: string): Promise<CopilotAction> {
  return apiFetch<CopilotAction>(`/copilot/actions/${id}/execute`, {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify({}),
  });
}

export function fetchCopilotKnowledge(): Promise<CopilotKnowledge[]> {
  return apiFetch<CopilotKnowledge[]>("/copilot/knowledge", { headers: getAuthHeaders() });
}

export function uploadCopilotKnowledge(file: File, options: {
  title?: string;
  asset_id?: string;
  document_kind?: string;
  source_page?: number;
}): Promise<CopilotKnowledge> {
  const body = new FormData();
  body.append("file", file);
  if (options.title) body.append("title", options.title);
  if (options.asset_id) body.append("asset_id", options.asset_id);
  if (options.document_kind) body.append("document_kind", options.document_kind);
  if (options.source_page) body.append("source_page", String(options.source_page));
  return apiFetch<CopilotKnowledge>("/copilot/knowledge", {
    method: "POST",
    headers: getAuthHeaders(),
    body,
    timeoutMs: 60_000,
  });
}

export function deleteCopilotKnowledge(id: string): Promise<void> {
  return apiFetch<void>(`/copilot/knowledge/${id}`, {
    method: "DELETE",
    headers: getAuthHeaders(),
  });
}

export function fetchCopilotRecommendations(): Promise<CopilotRecommendation[]> {
  return apiFetch<CopilotRecommendation[]>("/copilot/recommendations", {
    headers: getAuthHeaders(),
  });
}
