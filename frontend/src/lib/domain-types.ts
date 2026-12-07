export type WorkItemStatus =
  | "new"
  | "triaged"
  | "in_progress"
  | "blocked"
  | "awaiting_approval"
  | "completed"
  | "rejected"
  | "cancelled";

export type WorkItemPriority = "low" | "normal" | "high" | "urgent";

export interface WorkItem {
  id: string;
  code: string;
  title: string;
  source: string;
  sourceLabel: string;
  category: string;
  status: WorkItemStatus;
  priority: WorkItemPriority;
  owner: string;
  ownerInitials: string;
  age: string;
  dueLabel: string;
  description: string;
  aiRecommendation?: string;
}

export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired" | "cancelled";

export interface Approval {
  id: string;
  code: string;
  title: string;
  requestedBy: string;
  taskCode: string;
  age: string;
  risk: "low" | "medium" | "high";
  summary: string;
  status: ApprovalStatus;
  expiresAt?: string | null;
}

export interface Alert {
  id: string;
  severity: "critical" | "warning" | "info";
  title: string;
  detail: string;
  time: string;
  source: string;
}

export interface Agent {
  id: string;
  name: string;
  role: string;
  model: string;
  status: "running" | "idle" | "attention";
  successRate: number;
  handled: number;
  lastRun: string;
  description: string;
}

export interface Machine {
  id: string;
  name: string;
  code: string;
  machineType: string;
  status: "running" | "idle" | "maintenance" | "offline" | "fault";
}

export interface ProductionLine {
  id: string;
  name: string;
  product: string;
  status: "active" | "maintenance" | "inactive";
  machines: Machine[];
}

export interface Activity {
  id: string;
  actor: string;
  action: string;
  target: string;
  time: string;
  kind: "human" | "ai" | "system";
}

export interface Notification {
  id: string;
  title: string;
  detail: string;
  time: string;
  unread: boolean;
  href: string;
  kind: "approval" | "alert" | "mention" | "system";
}
