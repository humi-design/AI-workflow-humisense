import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export type ConnectorType =
  | "opcua"
  | "mqtt"
  | "rest"
  | "erp"
  | "email"
  | "teams"
  | "slack"
  | "whatsapp_business"
  | "canary"
  | "crm"
  | "custom"
  | "webhook"
  | "csv"
  | "other";

export type ConnectorStatus = "active" | "inactive" | "error";
export type ConnectorHealthStatus =
  | "healthy"
  | "degraded"
  | "error"
  | "inactive"
  | "not_configured"
  | "unknown";

export interface ConnectorCatalogItem {
  key: string;
  connector_type: ConnectorType;
  display_name: string;
  description: string;
  operational: boolean;
  capabilities: string[];
  credential_fields: string[];
  supports_webhook: boolean;
  supports_polling: boolean;
  status_note: string;
}

export interface ApiConnector {
  id: string;
  organization_id: string;
  name: string;
  connector_type: ConnectorType;
  status: ConnectorStatus;
  description: string | null;
  config: Record<string, unknown>;
  last_synced_at: string | null;
  last_health_check_at: string | null;
  last_error: string | null;
  last_error_at: string | null;
  consecutive_failures: number;
  has_credentials: boolean;
  has_webhook_secret: boolean;
  webhook_enabled: boolean;
  webhook_path: string | null;
  is_active: boolean;
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface ConnectorHealth {
  connector_id: string;
  status: ConnectorHealthStatus;
  operational: boolean;
  detail: string | null;
  last_run_at: string | null;
  last_success_at: string | null;
  consecutive_failures: number;
  open_quarantine: number;
  last_error: string | null;
  last_error_at: string | null;
}

export interface ConnectorIngestResult {
  run_id: string;
  connector_id: string;
  status: "running" | "succeeded" | "partial" | "failed";
  records_received: number;
  records_valid: number;
  records_ingested: number;
  records_duplicate: number;
  records_quarantined: number;
  records_failed: number;
}

export interface ConnectorRun {
  id: string;
  connector_id: string;
  run_type: string;
  status: string;
  started_at: string;
  completed_at: string | null;
  records_received: number;
  records_ingested: number;
  records_duplicate: number;
  records_quarantined: number;
  records_failed: number;
  error_message: string | null;
}

export interface ConnectorDelivery {
  id: string;
  connector_id: string;
  source: string;
  source_record_id: string;
  event_type: string;
  status: string;
  attempts: number;
  last_error: string | null;
  processed_at: string | null;
  created_at: string;
}

export interface ConnectorQuarantine {
  id: string;
  connector_id: string;
  delivery_id: string;
  error_code: string;
  error_message: string;
  payload: Record<string, unknown>;
  attempts: number;
  status: "open" | "retrying" | "resolved" | "discarded";
  created_at: string;
}

export async function fetchConnectorCatalog(): Promise<ConnectorCatalogItem[]> {
  return apiFetch<ConnectorCatalogItem[]>("/connectors/catalog");
}

export async function fetchConnectors(): Promise<ApiConnector[]> {
  return apiFetch<ApiConnector[]>("/connectors?limit=100", { headers: getAuthHeaders() });
}

export async function createConnector(payload: {
  name: string;
  connector_type: ConnectorType;
  description?: string;
  config?: Record<string, unknown>;
  credentials?: Record<string, string>;
  webhook_secret?: string;
}): Promise<ApiConnector> {
  return apiFetch<ApiConnector>("/connectors", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(payload),
  });
}

export async function connectConnector(connectorId: string): Promise<ApiConnector> {
  return apiFetch<ApiConnector>(`/connectors/${connectorId}/connect`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function disconnectConnector(connectorId: string): Promise<ApiConnector> {
  return apiFetch<ApiConnector>(`/connectors/${connectorId}/disconnect`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function fetchConnector(connectorId: string): Promise<ApiConnector> {
  return apiFetch<ApiConnector>(`/connectors/${connectorId}`, {
    headers: getAuthHeaders(),
  });
}

export async function fetchConnectorHealth(connectorId: string): Promise<ConnectorHealth> {
  return apiFetch<ConnectorHealth>(`/connectors/${connectorId}/health`, {
    headers: getAuthHeaders(),
  });
}

export async function uploadConnectorCsv(
  connectorId: string,
  file: File,
): Promise<ConnectorIngestResult> {
  const form = new FormData();
  form.append("file", file);
  return apiFetch<ConnectorIngestResult>(`/connectors/${connectorId}/csv`, {
    method: "POST",
    headers: getAuthHeaders(),
    body: form,
  });
}

export async function fetchConnectorRuns(connectorId: string): Promise<ConnectorRun[]> {
  return apiFetch<ConnectorRun[]>(`/connectors/${connectorId}/runs?limit=25`, {
    headers: getAuthHeaders(),
  });
}

export async function fetchConnectorQuarantine(
  connectorId: string,
): Promise<ConnectorQuarantine[]> {
  return apiFetch<ConnectorQuarantine[]>(
    `/connectors/${connectorId}/quarantine?status=open`,
    { headers: getAuthHeaders() },
  );
}

export async function retryConnectorQuarantine(
  connectorId: string,
  quarantineId: string,
): Promise<ConnectorIngestResult> {
  return apiFetch<ConnectorIngestResult>(
    `/connectors/${connectorId}/quarantine/${quarantineId}/retry`,
    { method: "POST", headers: getAuthHeaders() },
  );
}


export async function updateConnector(
  connectorId: string,
  payload: Partial<{
    name: string;
    description: string | null;
    config: Record<string, unknown>;
    credentials: Record<string, string>;
    webhook_secret: string;
    webhook_enabled: boolean;
    is_active: boolean;
    metadata_json: Record<string, unknown>;
  }>,
): Promise<ApiConnector> {
  return apiFetch<ApiConnector>(`/connectors/${connectorId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(payload),
  });
}

export async function testConnector(
  connectorId: string,
): Promise<{ authenticated: boolean; healthy: boolean; detail: string | null }> {
  return apiFetch(`/connectors/${connectorId}/test`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function syncConnector(connectorId: string): Promise<ConnectorIngestResult> {
  return apiFetch<ConnectorIngestResult>(`/connectors/${connectorId}/sync`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function rotateWebhookSecret(
  connectorId: string,
  webhookSecret: string,
): Promise<ApiConnector> {
  return apiFetch<ApiConnector>(`/connectors/${connectorId}/webhook-secret`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify({ webhook_secret: webhookSecret }),
  });
}

export async function fetchConnectorDeliveries(
  connectorId: string,
): Promise<ConnectorDelivery[]> {
  return apiFetch<ConnectorDelivery[]>(`/connectors/${connectorId}/deliveries?limit=50`, {
    headers: getAuthHeaders(),
  });
}

export async function discardConnectorQuarantine(
  connectorId: string,
  quarantineId: string,
  note?: string,
): Promise<ConnectorQuarantine> {
  return apiFetch<ConnectorQuarantine>(
    `/connectors/${connectorId}/quarantine/${quarantineId}/discard`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", ...getAuthHeaders() },
      body: JSON.stringify({ note }),
    },
  );
}
