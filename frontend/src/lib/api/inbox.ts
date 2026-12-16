import type { WorkItemPriority } from "@/lib/domain-types";

import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export type InboxItemType = "work_item" | "task" | "anomaly" | "document" | "copilot_investigation";

export type InboxCategory =
  | "all"
  | "needs_attention"
  | "my_tasks"
  | "ai_working"
  | "ai_partially_completed"
  | "ai_completed"
  | "awaiting_approval"
  | "waiting_on_others"
  | "industrial_alerts"
  | "completed";

export type InboxSort = "received" | "updated" | "priority" | "due";

export type InboxSourceGroup =
  | "all"
  | "email"
  | "teams"
  | "slack"
  | "whatsapp"
  | "production"
  | "ai_workforce";

export interface ApiInboxItem {
  id: string;
  item_type: InboxItemType;
  item_id: string;
  categories: InboxCategory[];
  primary_category: InboxCategory;
  title: string;
  source: string;
  source_label: string;
  sender: string | null;
  sender_email: string | null;
  received_at: string;
  context: string | null;
  priority: WorkItemPriority;
  assigned_employee_id: string | null;
  assigned_employee_name: string | null;
  status: string;
  ai_status: string | null;
  due_at: string | null;
  next_recommended_action: string;
  original_source_reference: string | null;
  work_item_id: string | null;
  task_id: string | null;
  approval_id: string | null;
  approval_status: string | null;
  latest_ai_execution_id: string | null;
  latest_ai_execution_status: string | null;
  investigation_id: string | null;
  document_id: string | null;
  anomaly_id: string | null;
  synthetic: boolean;
  is_overdue: boolean;
  updated_at: string;
  metadata_json: Record<string, unknown>;
}

export interface ApiInboxPage {
  items: ApiInboxItem[];
  total: number;
  limit: number;
  offset: number;
  counts: Record<string, number>;
  revision: string;
  generated_at: string;
}

export interface ApiInboxPoll {
  revision: string;
  counts: Record<string, number>;
  source_counts: Record<string, number>;
  status_counts: Record<string, number>;
  current_employee_id: string | null;
  latest_updated_at: string | null;
  generated_at: string;
}

export interface ApiInboxComment {
  id: string;
  item_type: string;
  item_id: string;
  author_user_id: string | null;
  author_name: string | null;
  body: string;
  source: string;
  created_at: string;
  metadata_json: Record<string, unknown>;
}

export interface ApiInboxAIExecution {
  id: string;
  status: string;
  provider: string;
  model: string;
  execution_type: string;
  input_summary: string | null;
  output_summary: string | null;
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface ApiInboxApproval {
  id: string;
  status: string;
  proposed_action: string;
  target_type: string;
  target_id: string | null;
  change_summary: string | null;
  requested_by_user_id: string;
  requested_by_name: string | null;
  decided_by_user_id: string | null;
  decided_by_name: string | null;
  decision_note: string | null;
  expires_at: string | null;
  decided_at: string | null;
  executed_at: string | null;
  created_at: string;
}

export interface ApiInboxDocument {
  id: string;
  title: string;
  document_type: string;
  source: string;
  status: string;
  mime_type: string | null;
  size_bytes: number | null;
  created_at: string;
}

export interface ApiInboxRecommendation {
  id: string;
  title: string;
  description: string;
  status: string;
  priority: string;
  approval_required: boolean;
  created_at: string;
}

export interface ApiInboxAuditEvent {
  id: string;
  action: string;
  actor_user_id: string | null;
  actor_type: string;
  result: string | null;
  occurred_at: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
}

export interface ApiInboxDetail {
  item: ApiInboxItem;
  allowed_statuses: string[];
  comments: ApiInboxComment[];
  ai_executions: ApiInboxAIExecution[];
  approvals: ApiInboxApproval[];
  documents: ApiInboxDocument[];
  recommendations: ApiInboxRecommendation[];
  audit_events: ApiInboxAuditEvent[];
  source_event: Record<string, unknown> | null;
  anomaly: Record<string, unknown> | null;
  investigation: Record<string, unknown> | null;
}

export interface InboxQuery {
  category?: InboxCategory;
  q?: string;
  source?: string;
  source_group?: InboxSourceGroup;
  priority?: WorkItemPriority;
  status?: string;
  assigned_employee_id?: string;
  sort?: InboxSort;
  direction?: "asc" | "desc";
  limit?: number;
  offset?: number;
}

export interface InboxWorkItemInput {
  title: string;
  description?: string;
  source?: string;
  source_record_id?: string;
  sender_name?: string;
  sender_email?: string;
  assigned_employee_id?: string | null;
  priority?: WorkItemPriority;
  category?: string;
  due_at?: string | null;
  original_source_reference?: string | null;
  metadata_json?: Record<string, unknown>;
}

export async function fetchInboxItems(params: InboxQuery = {}): Promise<ApiInboxPage> {
  const search = new URLSearchParams();
  search.set("limit", String(params.limit ?? 25));
  search.set("offset", String(params.offset ?? 0));
  if (params.category && params.category !== "all") search.set("category", params.category);
  if (params.q) search.set("q", params.q);
  if (params.source) search.set("source", params.source);
  if (params.source_group && params.source_group !== "all") {
    search.set("source_group", params.source_group);
  }
  if (params.priority) search.set("priority", params.priority);
  if (params.status) search.set("status", params.status);
  if (params.assigned_employee_id) {
    search.set("assigned_employee_id", params.assigned_employee_id);
  }
  if (params.sort) search.set("sort", params.sort);
  if (params.direction) search.set("direction", params.direction);
  return apiFetch<ApiInboxPage>(`/inbox/items?${search.toString()}`, {
    headers: getAuthHeaders(),
  });
}

export async function fetchInboxPoll(): Promise<ApiInboxPoll> {
  return apiFetch<ApiInboxPoll>("/inbox/poll", { headers: getAuthHeaders() });
}

export async function fetchInboxDetail(
  itemType: InboxItemType,
  itemId: string,
): Promise<ApiInboxDetail> {
  return apiFetch<ApiInboxDetail>(`/inbox/items/${itemType}/${itemId}`, {
    headers: getAuthHeaders(),
  });
}

export async function createInboxItem(payload: InboxWorkItemInput): Promise<ApiInboxItem> {
  return apiFetch<ApiInboxItem>("/inbox/items", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(payload),
  });
}

export async function assignInboxItem(
  itemType: InboxItemType,
  itemId: string,
  assignedEmployeeId: string | null,
): Promise<ApiInboxItem> {
  return apiFetch<ApiInboxItem>(`/inbox/items/${itemType}/${itemId}/assignment`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify({ assigned_employee_id: assignedEmployeeId }),
  });
}

export async function setInboxPriority(
  itemType: InboxItemType,
  itemId: string,
  priority: WorkItemPriority,
): Promise<ApiInboxItem> {
  return apiFetch<ApiInboxItem>(`/inbox/items/${itemType}/${itemId}/priority`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify({ priority }),
  });
}

export async function setInboxStatus(
  itemType: InboxItemType,
  itemId: string,
  status: string,
  note?: string,
): Promise<ApiInboxItem> {
  return apiFetch<ApiInboxItem>(`/inbox/items/${itemType}/${itemId}/status`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify({ status, note }),
  });
}

export async function resolveInboxItem(
  itemType: InboxItemType,
  itemId: string,
  note?: string,
): Promise<ApiInboxItem> {
  return apiFetch<ApiInboxItem>(`/inbox/items/${itemType}/${itemId}/resolve`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify({ note }),
  });
}

export async function reopenInboxItem(
  itemType: InboxItemType,
  itemId: string,
  note?: string,
): Promise<ApiInboxItem> {
  return apiFetch<ApiInboxItem>(`/inbox/items/${itemType}/${itemId}/reopen`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify({ note }),
  });
}

export async function addInboxComment(
  itemType: InboxItemType,
  itemId: string,
  body: string,
): Promise<ApiInboxComment> {
  return apiFetch<ApiInboxComment>(`/inbox/items/${itemType}/${itemId}/comments`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify({ body }),
  });
}
