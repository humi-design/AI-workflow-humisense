import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export type MiniSourceKey =
  | "all"
  | "email"
  | "teams"
  | "slack"
  | "whatsapp"
  | "production"
  | "ai_workforce";

export interface MiniSource {
  key: MiniSourceKey;
  label: string;
  available: boolean;
  count: number;
}

export interface MiniSummary {
  open_count: number;
  resolved_count: number;
  needs_attention_count: number;
  awaiting_approval_count: number;
  production_alert_count: number;
  unread_notification_count: number;
  notification_badge: number;
  current_employee_id: string | null;
  last_updated_at: string | null;
  generated_at: string;
  revision: string;
  sources: MiniSource[];
}

export type MiniNotificationKind =
  | "new_work"
  | "approval"
  | "ai_result"
  | "production_alert"
  | "failed_ai";

export interface MiniNotification {
  id: string;
  kind: MiniNotificationKind;
  title: string;
  detail: string | null;
  href: string;
  unread: boolean;
  created_at: string;
  entity_type: string | null;
  entity_id: string | null;
  notification_id: string | null;
}

export interface MiniNotifications {
  items: MiniNotification[];
  unread_count: number;
  generated_at: string;
}

export function fetchMiniSummary(): Promise<MiniSummary> {
  return apiFetch<MiniSummary>("/mini/summary", { headers: getAuthHeaders() });
}

export function fetchMiniNotifications(): Promise<MiniNotifications> {
  return apiFetch<MiniNotifications>("/mini/notifications", {
    headers: getAuthHeaders(),
  });
}

export function markNotificationRead(notificationId: string): Promise<void> {
  return apiFetch<void>(`/notifications/${notificationId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify({ status: "read" }),
  });
}
