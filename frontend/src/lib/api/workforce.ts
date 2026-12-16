import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export interface WorkforceAgent {
  id: string;
  key: string;
  name: string;
  description: string;
  agent_type: string;
  responsibilities: string[];
  provider: string | null;
  model: string | null;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  allowed_tools: string[];
  denied_tools: string[];
  permission_scope: string[];
  execution_limits: Record<string, unknown>;
  status: string;
  enabled: boolean;
  max_steps: number;
  is_system: boolean;
  run_count: number;
  active_runs: number;
  failed_runs: number;
  last_run_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface WorkforceRun {
  id: string;
  agent_id: string;
  agent_name: string | null;
  status: string;
  input_text: string;
  goal: string | null;
  output_text: string | null;
  understanding_json: Record<string, unknown>;
  plan_json: Record<string, unknown>;
  result_json: Record<string, unknown>;
  verification_json: Record<string, unknown>;
  risk_level: string;
  idempotency_key: string | null;
  task_id: string | null;
  escalation_task_id: string | null;
  error_code: string | null;
  error_message: string | null;
  trace_id: string;
  requested_by_user_id: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface WorkforceStep {
  id: string;
  step_number: number;
  step_key: string | null;
  title: string | null;
  kind: string;
  tool: string;
  status: string;
  depends_on: string[];
  requires_approval: boolean;
  approval_id: string | null;
  assigned_employee_id: string | null;
  risk_level: string;
  idempotency_key: string | null;
  attempt: number;
  max_attempts: number;
  input_json: Record<string, unknown>;
  output_json: Record<string, unknown>;
  evidence_json: Array<Record<string, unknown>>;
  verification_json: Record<string, unknown>;
  verified: boolean;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface WorkforceApproval {
  id: string;
  organization_id: string;
  task_id: string;
  requested_by_user_id: string;
  decided_by_user_id: string | null;
  proposed_action: string;
  target_type: string;
  target_id: string | null;
  change_summary: string | null;
  payload: Record<string, unknown>;
  version: number;
  parameters_hash: string | null;
  evidence_json: Array<Record<string, unknown>>;
  status: string;
  expires_at: string | null;
  decided_at: string | null;
  decision_note: string | null;
  revision_requested_at: string | null;
  revision_note: string | null;
  reassigned_to_user_id: string | null;
  reassigned_at: string | null;
  edited_by_user_id: string | null;
  edited_at: string | null;
  superseded_at: string | null;
  executed_at: string | null;
  execution_result: Record<string, unknown> | null;
  verification_result: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface WorkforceAuditEvent {
  id: string;
  action: string;
  actor_user_id: string | null;
  actor_type: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  result: string | null;
  occurred_at: string;
}

export interface WorkforceRunDetail extends WorkforceRun {
  agent: WorkforceAgent;
  steps: WorkforceStep[];
  approvals: WorkforceApproval[];
  audit_events: WorkforceAuditEvent[];
}

export interface WorkforceOverview {
  active_agents: number;
  assigned_work: number;
  running_executions: number;
  completed_work: number;
  failed_work: number;
  awaiting_approval: number;
  awaiting_employee: number;
  recent_runs: WorkforceRun[];
  pending_approvals: WorkforceApproval[];
  agents: WorkforceAgent[];
}

export interface WorkforceTool {
  name: string;
  description: string;
  category: string;
  required_permission: string;
  consequential: boolean;
  idempotent: boolean;
  max_attempts: number;
  implemented: boolean;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
}

export interface WorkforceToolCatalog {
  tools: WorkforceTool[];
  always_denied: string[];
  agent_blueprints: Array<Record<string, unknown>>;
}

export async function fetchWorkforceOverview(): Promise<WorkforceOverview> {
  return apiFetch<WorkforceOverview>("/workforce/overview", { headers: getAuthHeaders() });
}

export async function fetchWorkforceAgents(): Promise<WorkforceAgent[]> {
  return apiFetch<WorkforceAgent[]>("/workforce/agents", { headers: getAuthHeaders() });
}

export async function installDefaultAgents(): Promise<WorkforceAgent[]> {
  return apiFetch<WorkforceAgent[]>("/workforce/agents/defaults", {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function createWorkforceAgent(input: {
  key: string;
  name: string;
  description?: string;
  agent_type?: string;
  responsibilities?: string[];
  system_prompt: string;
  allowed_tools?: string[];
  denied_tools?: string[];
  permission_scope?: string[];
  execution_limits?: Record<string, unknown>;
  status?: string;
}): Promise<WorkforceAgent> {
  return apiFetch<WorkforceAgent>("/workforce/agents", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function updateWorkforceAgent(
  agentId: string,
  input: Partial<{
    name: string;
    description: string;
    responsibilities: string[];
    allowed_tools: string[];
    permission_scope: string[];
    execution_limits: Record<string, unknown>;
    status: string;
    enabled: boolean;
  }>,
): Promise<WorkforceAgent> {
  return apiFetch<WorkforceAgent>(`/workforce/agents/${agentId}`, {
    method: "PATCH",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function fetchWorkforceTools(): Promise<WorkforceToolCatalog> {
  return apiFetch<WorkforceToolCatalog>("/workforce/tools", { headers: getAuthHeaders() });
}

export async function startWorkforceRun(input: {
  agent_id: string;
  input_text: string;
  context?: Record<string, unknown>;
  task_id?: string;
  work_item_id?: string;
  idempotency_key?: string;
}): Promise<WorkforceRun> {
  return apiFetch<WorkforceRun>("/workforce/runs", {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function fetchWorkforceRuns(status?: string): Promise<WorkforceRun[]> {
  const query = status && status !== "all" ? `?status=${encodeURIComponent(status)}` : "";
  return apiFetch<WorkforceRun[]>(`/workforce/runs${query}`, { headers: getAuthHeaders() });
}

export async function fetchWorkforceRun(runId: string): Promise<WorkforceRunDetail> {
  return apiFetch<WorkforceRunDetail>(`/workforce/runs/${runId}`, { headers: getAuthHeaders() });
}

export async function cancelWorkforceRun(runId: string): Promise<WorkforceRun> {
  return apiFetch<WorkforceRun>(`/workforce/runs/${runId}/cancel`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function resumeWorkforceRun(runId: string, note?: string): Promise<WorkforceRun> {
  return apiFetch<WorkforceRun>(`/workforce/runs/${runId}/resume`, {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ note: note || null }),
  });
}

export async function retryWorkforceRun(runId: string): Promise<WorkforceRun> {
  return apiFetch<WorkforceRun>(`/workforce/runs/${runId}/retry`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function fetchWorkforceApprovals(status = "pending"): Promise<WorkforceApproval[]> {
  const query = status === "all" ? "" : `?status=${encodeURIComponent(status)}`;
  return apiFetch<WorkforceApproval[]>(`/workforce/approvals${query}`, {
    headers: getAuthHeaders(),
  });
}

export async function fetchWorkforceApproval(approvalId: string): Promise<WorkforceApproval> {
  return apiFetch<WorkforceApproval>(`/workforce/approvals/${approvalId}`, {
    headers: getAuthHeaders(),
  });
}

export async function editWorkforceApproval(
  approvalId: string,
  input: {
    proposed_action?: string;
    change_summary?: string;
    payload?: Record<string, unknown>;
    evidence_json?: Array<Record<string, unknown>>;
    edit_note?: string;
  },
): Promise<WorkforceApproval> {
  return apiFetch<WorkforceApproval>(`/workforce/approvals/${approvalId}/edit`, {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function requestWorkforceApprovalRevision(
  approvalId: string,
  note: string,
): Promise<WorkforceApproval> {
  return apiFetch<WorkforceApproval>(`/workforce/approvals/${approvalId}/revision`, {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ note }),
  });
}

export async function reassignWorkforceApproval(
  approvalId: string,
  userId: string,
  note?: string,
): Promise<WorkforceApproval> {
  return apiFetch<WorkforceApproval>(`/workforce/approvals/${approvalId}/reassign`, {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, note: note || null }),
  });
}

export async function decideWorkforceApproval(
  approvalId: string,
  status: "approved" | "rejected",
  decisionNote?: string,
): Promise<WorkforceApproval> {
  return apiFetch<WorkforceApproval>(`/workforce/approvals/${approvalId}/decision`, {
    method: "POST",
    headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ status, decision_note: decisionNote || null }),
  });
}
