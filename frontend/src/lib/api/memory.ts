import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export type MemoryType =
  | "organizational_knowledge"
  | "industrial_knowledge"
  | "machine_history"
  | "production_history"
  | "previous_investigation"
  | "employee_decision"
  | "approved_recommendation"
  | "task_history"
  | "workflow_outcome"
  | "document_report"
  | "operational_procedure"
  | "business_information";

export type MemoryAccessScope = "organization" | "department" | "private";
export type MemoryVerificationStatus = "unverified" | "verified" | "outdated" | "incorrect";
export type MemorySearchMode = "keyword" | "semantic" | "hybrid";
export type MemoryFeedbackType = "confirm" | "correct" | "outdated" | "incorrect" | "missing_context";

export interface MemoryRecord {
  id: string;
  organization_id: string;
  memory_type: MemoryType;
  title: string;
  content: string;
  summary: string | null;
  source: string;
  source_id: string | null;
  source_reference: string | null;
  document_id: string | null;
  knowledge_record_id: string | null;
  access_scope: MemoryAccessScope;
  department_id: string | null;
  owner_user_id: string | null;
  created_by_user_id: string | null;
  verified_by_user_id: string | null;
  verification_status: MemoryVerificationStatus;
  verification_note: string | null;
  is_ai_generated: boolean;
  version: number;
  content_hash: string;
  duplicate_of_id: string | null;
  tags: string[];
  metadata_json: Record<string, unknown>;
  retention_until: string | null;
  last_verified_at: string | null;
  chunk_count: number;
  feedback_count: number;
  created_at: string;
  updated_at: string;
}

export interface MemorySearchResult {
  record: MemoryRecord;
  chunk: string;
  section: string | null;
  score: number;
  keyword_score: number;
  semantic_score: number;
  source_rank: number;
  citation: string;
  mode: MemorySearchMode;
}

export interface MemorySearchResponse {
  query: string;
  mode: MemorySearchMode;
  results: MemorySearchResult[];
  total: number;
}

export interface MemoryStats {
  total: number;
  verified: number;
  unverified: number;
  outdated: number;
  incorrect: number;
  feedback_open: number;
  by_type: Record<string, number>;
  by_source: Record<string, number>;
}

export interface MemoryVersion {
  id: string;
  version: number;
  title: string;
  content: string;
  summary: string | null;
  source_reference: string | null;
  change_reason: string | null;
  created_by_user_id: string | null;
  created_at: string;
}

export interface MemoryFeedback {
  id: string;
  memory_record_id: string;
  user_id: string | null;
  feedback_type: MemoryFeedbackType;
  note: string | null;
  corrected_title: string | null;
  corrected_content: string | null;
  corrected_summary: string | null;
  status: string;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface MemoryDetail extends MemoryRecord {
  versions: MemoryVersion[];
  feedback: MemoryFeedback[];
  chunks: Array<{
    id: string;
    chunk_index: number;
    content: string;
    token_count: number;
    embedding_model: string;
    section: string | null;
    source_reference: string | null;
    metadata_json: Record<string, unknown>;
    created_at: string;
  }>;
  learning_events: Array<{
    id: string;
    memory_record_id: string | null;
    event_type: string;
    outcome: string;
    details_json: Record<string, unknown>;
    source: string | null;
    source_id: string | null;
    created_by_user_id: string | null;
    created_at: string;
  }>;
}

export interface MemoryRecordCreateInput {
  memory_type: MemoryType;
  title: string;
  content: string;
  summary?: string | null;
  source?: string;
  source_id?: string | null;
  source_reference?: string | null;
  access_scope?: MemoryAccessScope;
  department_id?: string | null;
  tags?: string[];
  metadata_json?: Record<string, unknown>;
  verification_status?: MemoryVerificationStatus;
  verification_note?: string | null;
  is_ai_generated?: boolean;
}

export interface MemoryIngestResult {
  record: MemoryRecord;
  duplicate: boolean;
  chunks: number;
  embedding_model: string;
}

export interface MemoryFeedbackInput {
  feedback_type: MemoryFeedbackType;
  note?: string | null;
  corrected_title?: string | null;
  corrected_content?: string | null;
  corrected_summary?: string | null;
}

const jsonHeaders = () => ({ "Content-Type": "application/json", ...getAuthHeaders() });

export function fetchMemoryStats(): Promise<MemoryStats> {
  return apiFetch<MemoryStats>("/memory/stats", { headers: getAuthHeaders() });
}

export function searchMemory(params: {
  q?: string;
  mode?: MemorySearchMode;
  memoryType?: MemoryType | "";
  verificationStatus?: MemoryVerificationStatus | "";
  accessScope?: MemoryAccessScope | "";
  tag?: string;
  limit?: number;
}): Promise<MemorySearchResponse> {
  const search = new URLSearchParams();
  if (params.q?.trim()) search.set("q", params.q.trim());
  if (params.mode) search.set("mode", params.mode);
  if (params.memoryType) search.set("memory_type", params.memoryType);
  if (params.verificationStatus) search.set("verification_status", params.verificationStatus);
  if (params.accessScope) search.set("access_scope", params.accessScope);
  if (params.tag?.trim()) search.set("tag", params.tag.trim());
  search.set("limit", String(params.limit ?? 30));
  return apiFetch<MemorySearchResponse>(`/memory/search?${search.toString()}`, {
    headers: getAuthHeaders(),
  });
}

export function fetchMemoryDetail(recordId: string): Promise<MemoryDetail> {
  return apiFetch<MemoryDetail>(`/memory/records/${recordId}`, { headers: getAuthHeaders() });
}

export function createMemoryRecord(payload: MemoryRecordCreateInput): Promise<MemoryIngestResult> {
  return apiFetch<MemoryIngestResult>("/memory/records", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(payload),
  });
}

export function addMemoryFeedback(
  recordId: string,
  payload: MemoryFeedbackInput,
): Promise<MemoryFeedback> {
  return apiFetch<MemoryFeedback>(`/memory/records/${recordId}/feedback`, {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(payload),
  });
}

export function deleteMemoryRecord(recordId: string): Promise<void> {
  return apiFetch<void>(`/memory/records/${recordId}`, {
    method: "DELETE",
    headers: getAuthHeaders(),
  });
}

export function ingestMemoryUpload(payload: {
  file: File;
  memoryType?: MemoryType;
  accessScope?: MemoryAccessScope;
  tags?: string;
  title?: string;
}): Promise<MemoryIngestResult> {
  const form = new FormData();
  form.set("file", payload.file);
  if (payload.memoryType) form.set("memory_type", payload.memoryType);
  if (payload.accessScope) form.set("access_scope", payload.accessScope);
  if (payload.tags?.trim()) form.set("tags", payload.tags.trim());
  if (payload.title?.trim()) form.set("title", payload.title.trim());
  return apiFetch<MemoryIngestResult>("/memory/ingest/upload", {
    method: "POST",
    headers: getAuthHeaders(),
    body: form,
    timeoutMs: 60_000,
  });
}
