import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export type ApiTaskStatus =
  | "new"
  | "classified"
  | "assigned"
  | "ai_working"
  | "ai_partially_completed"
  | "ai_completed"
  | "employee_required"
  | "awaiting_approval"
  | "approved"
  | "executing"
  | "completed"
  | "rejected"
  | "failed"
  | "cancelled";

export interface ApiTask {
  id: string;
  organization_id: string;
  assigned_employee_id: string | null;
  title: string;
  description: string | null;
  status: ApiTaskStatus;
  priority: "low" | "normal" | "high" | "urgent";
  category: string | null;
  requires_approval: boolean;
  ai_required: boolean;
  due_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApiTaskComment {
  id: string;
  task_id: string;
  author_user_id: string | null;
  body: string;
  created_at: string;
}

export interface ApiAuditEvent {
  id: string;
  actor_user_id: string | null;
  actor_type: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  occurred_at: string;
  request_id: string | null;
}

export async function fetchTasks(params?: {
  status?: string;
  assignedEmployeeId?: string;
}): Promise<ApiTask[]> {
  const search = new URLSearchParams({ limit: "200" });
  if (params?.status) search.set("status", params.status);
  if (params?.assignedEmployeeId) search.set("assigned_employee_id", params.assignedEmployeeId);
  return apiFetch<ApiTask[]>(`/tasks?${search.toString()}`, { headers: getAuthHeaders() });
}

export async function createTask(payload: {
  title: string;
  description?: string;
  priority?: string;
  assigned_employee_id?: string;
  due_at?: string;
}): Promise<ApiTask> {
  return apiFetch<ApiTask>("/tasks", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(payload),
  });
}

export async function updateTask(
  taskId: string,
  payload: Partial<{
    title: string;
    description: string;
    priority: string;
    assigned_employee_id: string | null;
    due_at: string | null;
  }>,
): Promise<ApiTask> {
  return apiFetch<ApiTask>(`/tasks/${taskId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(payload),
  });
}

export async function transitionTask(taskId: string, status: ApiTaskStatus): Promise<ApiTask> {
  return apiFetch<ApiTask>(`/tasks/${taskId}/status`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify({ status }),
  });
}

export async function fetchTaskComments(taskId: string): Promise<ApiTaskComment[]> {
  return apiFetch<ApiTaskComment[]>(`/tasks/${taskId}/comments`, {
    headers: getAuthHeaders(),
  });
}

export async function addTaskComment(taskId: string, body: string): Promise<ApiTaskComment> {
  return apiFetch<ApiTaskComment>(`/tasks/${taskId}/comments`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify({ body }),
  });
}

export async function fetchAuditEvents(params?: {
  entityType?: string;
  entityId?: string;
  limit?: number;
}): Promise<ApiAuditEvent[]> {
  const search = new URLSearchParams({ limit: String(params?.limit ?? 100) });
  if (params?.entityType) search.set("entity_type", params.entityType);
  if (params?.entityId) search.set("entity_id", params.entityId);
  return apiFetch<ApiAuditEvent[]>(`/audit-events?${search.toString()}`, {
    headers: getAuthHeaders(),
  });
}

export interface AuditVerification {
  valid: boolean;
  checked: number;
  last_hash?: string | null;
  broken_event_id?: string;
  reason?: string;
}

export async function verifyAuditChain(): Promise<AuditVerification> {
  return apiFetch<AuditVerification>("/audit-events/verify", {
    headers: getAuthHeaders(),
  });
}

export async function downloadAuditExport(format: "csv" | "json"): Promise<void> {
  const base = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";
  const token = (await import("./session")).getAccessToken();
  const response = await fetch(`${base}/audit-events/export?format=${format}`, {
    credentials: "include",
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!response.ok) {
    throw new Error(`Audit export failed with status ${response.status}.`);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `audit-events.${format}`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
