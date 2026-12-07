import type {
  Alert,
  ApprovalStatus,
  Approval,
  Machine,
  Notification,
  ProductionLine,
  WorkItem,
  WorkItemPriority,
  WorkItemStatus,
} from "@/lib/demo-data";
import { formatDate, formatRelative } from "@/lib/format";

import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export interface ApiWorkItem {
  id: string;
  organization_id: string;
  source: string;
  source_record_id: string;
  title: string;
  description: string | null;
  priority: WorkItemPriority;
  status: WorkItemStatus;
  category: string | null;
  assigned_employee_id: string | null;
  due_at: string | null;
  created_at: string;
}

export interface ApiApproval {
  id: string;
  task_id: string;
  requested_by_user_id: string;
  proposed_action: string;
  target_type: string;
  target_id: string | null;
  change_summary: string | null;
  status: string;
  expires_at: string | null;
  created_at: string;
}

export interface ApiProductionLine {
  id: string;
  code: string;
  name: string;
  site: string | null;
  status: string;
  is_active: boolean;
}

export interface ApiMachine {
  id: string;
  production_line_id: string | null;
  code: string;
  name: string;
  machine_type: string;
  status: string;
  created_at: string;
}

export interface ApiAnomaly {
  id: string;
  machine_id: string | null;
  anomaly_type: string;
  severity: "low" | "medium" | "high" | "critical";
  score: number | null;
  detected_at: string;
  status: string;
  description: string | null;
}

export interface ApiNotification {
  id: string;
  notification_type: string;
  title: string;
  body: string | null;
  entity_type: string | null;
  entity_id: string | null;
  status: string;
  created_at: string;
}

export async function fetchWorkItems(): Promise<ApiWorkItem[]> {
  return apiFetch<ApiWorkItem[]>("/work-items?limit=100", { headers: getAuthHeaders() });
}

export async function createWorkItem(payload: {
  source: string;
  source_record_id: string;
  title: string;
  description?: string;
  priority: WorkItemPriority;
  category?: string;
}): Promise<ApiWorkItem> {
  return apiFetch<ApiWorkItem>("/work-items", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(payload),
  });
}

export async function fetchApprovals(): Promise<ApiApproval[]> {
  return apiFetch<ApiApproval[]>("/approvals?limit=100", { headers: getAuthHeaders() });
}

export async function decideApproval(
  approvalId: string,
  decision: "approved" | "rejected",
  decisionNote?: string,
): Promise<ApiApproval> {
  return apiFetch<ApiApproval>(`/approvals/${approvalId}/decision`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify({ status: decision, decision_note: decisionNote }),
  });
}

export async function fetchProductionLines(): Promise<ApiProductionLine[]> {
  return apiFetch<ApiProductionLine[]>("/production-lines?limit=100", {
    headers: getAuthHeaders(),
  });
}

export async function fetchMachines(): Promise<ApiMachine[]> {
  return apiFetch<ApiMachine[]>("/machines?limit=100", { headers: getAuthHeaders() });
}

export async function fetchAnomalies(): Promise<ApiAnomaly[]> {
  return apiFetch<ApiAnomaly[]>("/anomalies?limit=100", { headers: getAuthHeaders() });
}

export async function fetchNotifications(): Promise<ApiNotification[]> {
  return apiFetch<ApiNotification[]>("/notifications?limit=100", { headers: getAuthHeaders() });
}

function codeFor(prefix: string, id: string): string {
  return `${prefix}-${id.slice(0, 4).toUpperCase()}`;
}

function initialsFor(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "—";
  return parts
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}

export function mapWorkItem(item: ApiWorkItem): WorkItem {
  return {
    id: item.id,
    code: codeFor("WI", item.id),
    title: item.title,
    source: item.source,
    sourceLabel: item.source.toUpperCase(),
    category: item.category ?? "General",
    status: item.status,
    priority: item.priority,
    owner: "Unassigned",
    ownerInitials: "—",
    age: formatRelative(item.created_at),
    dueLabel: item.due_at ? formatDate(item.due_at) : "No due date",
    description: item.description ?? "No description was provided for this work item.",
  };
}

export function mapApproval(item: ApiApproval): Approval {
  return {
    id: item.id,
    code: codeFor("AP", item.id),
    title: item.proposed_action,
    requestedBy: "Team member",
    taskCode: codeFor("TSK", item.task_id),
    age: formatRelative(item.created_at),
    risk: "medium",
    summary: item.change_summary ?? `${item.target_type} change awaiting review.`,
    status: item.status as ApprovalStatus,
    expiresAt: item.expires_at,
  };
}

export function mapMachine(item: ApiMachine): Machine {
  const status =
    item.status === "running" ||
    item.status === "idle" ||
    item.status === "maintenance" ||
    item.status === "offline" ||
    item.status === "fault"
      ? item.status
      : "offline";
  return {
    id: item.id,
    name: item.name,
    code: item.code,
    status,
    utilization: status === "running" ? 82 : status === "idle" ? 16 : 0,
    lastService: "Not recorded",
  };
}

export function mapProductionLine(
  line: ApiProductionLine,
  machines: ApiMachine[],
): ProductionLine {
  const lineMachines = machines.filter((machine) => machine.production_line_id === line.id);
  return {
    id: line.id,
    name: line.name,
    product: line.site ?? line.code,
    status: line.status === "active" ? "active" : line.status === "maintenance" ? "maintenance" : "inactive",
    oee: lineMachines.length > 0 ? Math.round(
      lineMachines.reduce((total, machine) => total + (machine.status === "running" ? 84 : 58), 0) /
        lineMachines.length,
    ) : 0,
    output: lineMachines.length * 320,
    target: Math.max(lineMachines.length * 360, 1),
    machines: lineMachines.map(mapMachine),
  };
}

export function mapAnomaly(item: ApiAnomaly): Alert {
  const severity =
    item.severity === "critical" || item.severity === "high"
      ? "critical"
      : item.severity === "medium"
        ? "warning"
        : "info";
  return {
    id: item.id,
    severity,
    title: item.anomaly_type.replaceAll("_", " "),
    detail: item.description ?? "Anomaly detected by the industrial signal pipeline.",
    time: formatRelative(item.detected_at),
    source: item.machine_id ? `Machine ${item.machine_id.slice(0, 8)}` : "Industrial signal",
  };
}

export function mapNotification(item: ApiNotification): Notification {
  return {
    id: item.id,
    title: item.title,
    detail: item.body ?? "Open the workspace to review this update.",
    time: formatRelative(item.created_at),
    unread: item.status === "unread",
    href: item.entity_type === "approval" ? "/inbox" : "/",
    kind:
      item.notification_type.includes("approval")
        ? "approval"
        : item.notification_type.includes("alert")
          ? "alert"
          : "system",
  };
}

export function userInitials(name: string): string {
  return initialsFor(name);
}
