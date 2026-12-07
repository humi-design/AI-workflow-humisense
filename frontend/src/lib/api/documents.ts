import { apiFetch } from "./client";
import { getAccessToken, getAuthHeaders } from "./session";

export type DocumentStatus = "pending" | "available" | "failed";
export type KnowledgeStatus = "draft" | "active" | "archived";

export interface ApiDocument {
  id: string;
  organization_id: string;
  title: string;
  document_type: string;
  source: string;
  mime_type: string | null;
  size_bytes: number | null;
  status: DocumentStatus;
  checksum: string | null;
  work_item_id: string | null;
  task_id: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface ApiDocumentVersion {
  version: number;
  storage_key: string;
  checksum: string;
  size_bytes: number;
  mime_type: string;
  original_filename: string;
  uploaded_at: string;
  uploaded_by_user_id: string | null;
}

export interface ApiKnowledgeRecord {
  id: string;
  organization_id: string;
  title: string;
  content: string;
  summary: string | null;
  knowledge_type: string;
  source: string;
  tags: string[];
  status: KnowledgeStatus;
  version: number;
  document_id: string | null;
  work_item_id: string | null;
  task_id: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export async function fetchDocuments(params?: {
  q?: string;
  documentType?: string;
  status?: string;
}): Promise<ApiDocument[]> {
  const search = new URLSearchParams({ limit: "200" });
  if (params?.q) search.set("q", params.q);
  if (params?.documentType) search.set("document_type", params.documentType);
  if (params?.status) search.set("status", params.status);
  return apiFetch<ApiDocument[]>(`/documents?${search.toString()}`, {
    headers: getAuthHeaders(),
  });
}

export async function uploadDocument(input: {
  file: File;
  title?: string;
  documentType?: string;
  workItemId?: string;
  taskId?: string;
}): Promise<ApiDocument> {
  const form = new FormData();
  form.append("file", input.file);
  if (input.title) form.append("title", input.title);
  if (input.documentType) form.append("document_type", input.documentType);
  if (input.workItemId) form.append("work_item_id", input.workItemId);
  if (input.taskId) form.append("task_id", input.taskId);
  return apiFetch<ApiDocument>("/documents/upload", {
    method: "POST",
    headers: getAuthHeaders(),
    body: form,
  });
}

export async function uploadDocumentVersion(documentId: string, file: File): Promise<ApiDocument> {
  const form = new FormData();
  form.append("file", file);
  return apiFetch<ApiDocument>(`/documents/${documentId}/versions`, {
    method: "POST",
    headers: getAuthHeaders(),
    body: form,
  });
}

export async function fetchDocumentVersions(documentId: string): Promise<ApiDocumentVersion[]> {
  return apiFetch<ApiDocumentVersion[]>(`/documents/${documentId}/versions`, {
    headers: getAuthHeaders(),
  });
}

export async function archiveDocument(documentId: string): Promise<void> {
  await apiFetch(`/documents/${documentId}`, {
    method: "DELETE",
    headers: getAuthHeaders(),
  });
}

export async function downloadDocument(documentId: string, version?: number): Promise<void> {
  const token = getAccessToken();
  const base = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";
  const query = version ? `?version=${version}` : "";
  const response = await fetch(`${base}/documents/${documentId}/download${query}`, {
    credentials: "include",
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!response.ok) {
    throw new Error(`Download failed with status ${response.status}.`);
  }
  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = match?.[1] ?? "document";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export async function fetchKnowledge(params?: {
  q?: string;
  knowledgeType?: string;
  status?: string;
  tag?: string;
}): Promise<ApiKnowledgeRecord[]> {
  const search = new URLSearchParams({ limit: "200" });
  if (params?.q) search.set("q", params.q);
  if (params?.knowledgeType) search.set("knowledge_type", params.knowledgeType);
  if (params?.status) search.set("status", params.status);
  if (params?.tag) search.set("tag", params.tag);
  return apiFetch<ApiKnowledgeRecord[]>(`/knowledge-records?${search.toString()}`, {
    headers: getAuthHeaders(),
  });
}

export async function createKnowledge(input: {
  title: string;
  content: string;
  summary?: string;
  knowledgeType: string;
  tags: string[];
  status: KnowledgeStatus;
  documentId?: string;
}): Promise<ApiKnowledgeRecord> {
  return apiFetch<ApiKnowledgeRecord>("/knowledge-records", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify({
      title: input.title,
      content: input.content,
      summary: input.summary,
      knowledge_type: input.knowledgeType,
      source: "ui",
      source_record_id: `ui-${Date.now()}`,
      tags: input.tags,
      status: input.status,
      document_id: input.documentId,
    }),
  });
}

export async function updateKnowledge(
  recordId: string,
  payload: Partial<{
    title: string;
    content: string;
    summary: string | null;
    knowledge_type: string;
    tags: string[];
    status: KnowledgeStatus;
  }>,
): Promise<ApiKnowledgeRecord> {
  return apiFetch<ApiKnowledgeRecord>(`/knowledge-records/${recordId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(payload),
  });
}
