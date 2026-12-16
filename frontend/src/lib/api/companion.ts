import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export type CompanionReferenceType =
  | "work_item"
  | "task"
  | "machine"
  | "production_line"
  | "conversation"
  | "investigation"
  | "document"
  | "knowledge";

export type CompanionHandoffType =
  | "task"
  | "workforce"
  | "investigation"
  | "report"
  | "approval";

export interface CompanionContextRef {
  type: CompanionReferenceType;
  id: string;
  label?: string | null;
}

export interface CompanionCitation {
  citation_id: string;
  source_type: string;
  source_id: string | null;
  title: string;
  excerpt: string;
  metadata: Record<string, unknown>;
  synthetic: boolean;
  retrieved_at: string | null;
}

export interface CompanionContextSection {
  name: string;
  status: string;
  count: number;
  detail: string | null;
}

export interface CompanionMessage {
  id: string;
  organization_id: string;
  conversation_id: string;
  sender_user_id: string | null;
  sequence: number;
  role: "system" | "user" | "assistant" | "tool";
  content: string;
  token_count: number | null;
  metadata_json: Record<string, unknown>;
  citations: CompanionCitation[];
  context_refs: CompanionContextRef[];
  provider: string | null;
  model: string | null;
  used_llm: boolean;
  created_at: string;
}

export interface CompanionConversation {
  id: string;
  organization_id: string;
  created_by_user_id: string | null;
  title: string;
  status: string;
  context_refs: CompanionContextRef[];
  retention_days: number;
  message_count: number;
  last_message_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CompanionConversationDetail {
  conversation: CompanionConversation;
  messages: CompanionMessage[];
  citations: CompanionCitation[];
  context_sections: CompanionContextSection[];
  warnings: string[];
}

export interface CompanionHandoff {
  type: CompanionHandoffType;
  status: string;
  conversation_id: string;
  task_id: string | null;
  run_id: string | null;
  approval_id: string | null;
  investigation_id: string | null;
  requires_approval: boolean;
  message: string;
}

const jsonHeaders = () => ({ "Content-Type": "application/json", ...getAuthHeaders() });

export function fetchCompanionConversations(query?: string): Promise<CompanionConversation[]> {
  const search = new URLSearchParams();
  if (query?.trim()) search.set("query", query.trim());
  const suffix = search.toString() ? `?${search.toString()}` : "";
  return apiFetch<CompanionConversation[]>(`/companion/conversations${suffix}`, {
    headers: getAuthHeaders(),
  });
}

export function createCompanionConversation(payload: {
  title?: string;
  context_refs?: CompanionContextRef[];
}): Promise<CompanionConversation> {
  return apiFetch<CompanionConversation>("/companion/conversations", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(payload),
  });
}

export function fetchCompanionConversation(id: string): Promise<CompanionConversationDetail> {
  return apiFetch<CompanionConversationDetail>(`/companion/conversations/${id}`, {
    headers: getAuthHeaders(),
  });
}

export function updateCompanionConversation(
  id: string,
  payload: { title: string; context_refs?: CompanionContextRef[] },
): Promise<CompanionConversation> {
  return apiFetch<CompanionConversation>(`/companion/conversations/${id}`, {
    method: "PATCH",
    headers: jsonHeaders(),
    body: JSON.stringify(payload),
  });
}

export function deleteCompanionConversation(id: string): Promise<void> {
  return apiFetch<void>(`/companion/conversations/${id}`, {
    method: "DELETE",
    headers: getAuthHeaders(),
  });
}

export function sendCompanionMessage(
  conversationId: string,
  payload: { content: string; context_refs?: CompanionContextRef[] },
): Promise<CompanionConversationDetail> {
  return apiFetch<CompanionConversationDetail>(
    `/companion/conversations/${conversationId}/messages`,
    {
      method: "POST",
      headers: jsonHeaders(),
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    },
  );
}

export function handoffCompanionConversation(
  conversationId: string,
  payload: {
    type: CompanionHandoffType;
    title?: string;
    instructions?: string;
    agent_key?: string;
    priority?: "low" | "normal" | "high" | "urgent";
    assigned_employee_id?: string;
  },
): Promise<CompanionHandoff> {
  return apiFetch<CompanionHandoff>(
    `/companion/conversations/${conversationId}/handoff`,
    {
      method: "POST",
      headers: jsonHeaders(),
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    },
  );
}
