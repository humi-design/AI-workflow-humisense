import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export interface CanaryHealth {
  connector_id: string;
  status: string;
  authenticated: boolean;
  views_reachable: boolean;
  licensed: boolean;
  latency_ms: number | null;
  error_category: string | null;
  detail: string | null;
  checked_at: string | null;
  simulated: boolean;
}

export interface CanarySyncState {
  enabled: boolean;
  live_enabled: boolean;
  paused: boolean;
  status: string;
  historical_window_hours: number;
  live_interval_seconds: number;
  checkpoint: Record<string, unknown>;
  last_attempt_at: string | null;
  last_success_at: string | null;
  last_error: string | null;
  last_error_at: string | null;
  last_run_id: string | null;
}

export interface CanaryConnectionSummary {
  id: string;
  name: string;
  description: string | null;
  status: string;
  is_active: boolean;
  simulated: boolean;
  site_id: string | null;
  view: string | null;
  tag_count: number;
  selected_tag_count: number;
  monitored_tag_count: number;
  last_sync_at: string | null;
  last_error: string | null;
  health: CanaryHealth | null;
  sync_state: CanarySyncState | null;
}

export interface CanaryConnection extends CanaryConnectionSummary {
  config: Record<string, unknown>;
  has_credentials: boolean;
}

export interface CanaryOverview {
  connections: CanaryConnectionSummary[];
  total_tags: number;
  selected_tags: number;
  monitored_tags: number;
  live_tags: number;
  delayed_tags: number;
  stale_tags: number;
  missing_tags: number;
  bad_quality_tags: number;
  last_sync_at: string | null;
  warnings: string[];
}

export interface CanaryTag {
  id: string;
  organization_id: string;
  connector_id: string;
  source_tag_id: string;
  name: string;
  path: string | null;
  description: string | null;
  data_type: string | null;
  engineering_unit: string | null;
  asset_type: string | null;
  asset_instance: string | null;
  properties: Record<string, unknown>;
  machine_id: string | null;
  production_line_id: string | null;
  mapping_source: string | null;
  is_selected: boolean;
  monitoring_enabled: boolean;
  expected_interval_seconds: number | null;
  delayed_after_seconds: number | null;
  stale_after_seconds: number | null;
  last_source_at: string | null;
  last_ingested_at: string | null;
  last_quality_code: number | null;
  last_quality_description: string | null;
  last_quality_category: string | null;
  last_freshness: string | null;
  created_at: string;
  updated_at: string;
}

export interface CanaryTagPage {
  items: CanaryTag[];
  total: number;
  limit: number;
  offset: number;
}

export interface CanaryAsset {
  id: string;
  view_name: string;
  asset_type: string;
  parent_type: string | null;
  instance_path: string;
  tags: string[];
  machine_id: string | null;
  production_line_id: string | null;
  metadata_json: Record<string, unknown>;
}

export interface CanaryPoint {
  timestamp: string;
  timestamp_text: string;
  value: unknown;
  quality_code: number | null;
  quality_description: string | null;
  quality_category: string | null;
}

export interface CanaryData {
  data: Record<string, CanaryPoint[]>;
  continuation: string[];
  simulated: boolean;
  aggregate_name?: string | null;
  aggregate_interval?: string | null;
}

export interface CanarySyncResult {
  run_id: string;
  connector_id: string;
  status: string;
  records_received: number;
  records_ingested: number;
  records_duplicate: number;
  records_missing: number;
  records_bad_quality: number;
  tags_synced: number;
  window_start: string | null;
  window_end: string | null;
  simulated: boolean;
  error: string | null;
}

export interface CanaryDiscovery {
  views: string[];
  nodes: Record<string, unknown>;
  tags: string[];
  properties: Record<string, unknown>;
  assets: CanaryAsset[];
  continuation: string[];
  simulated: boolean;
}

export interface CanaryTestResult {
  authenticated: boolean;
  views_reachable: boolean;
  licensed: boolean;
  latency_ms: number | null;
  auth_method: string;
  endpoint: string;
  detail: string | null;
  error_category: string | null;
  simulated: boolean;
}

export interface CreateCanaryConnectionInput {
  name: string;
  description?: string;
  base_url?: string;
  historian_host?: string;
  historian_port?: number;
  site_id?: string;
  view?: string;
  path?: string;
  auth_method: "anonymous" | "windows" | "access_token";
  access_token?: string;
  username?: string;
  password?: string;
  tls_verify?: boolean;
  historical_window_hours?: number;
  live_enabled?: boolean;
  sync_enabled?: boolean;
  simulation?: boolean;
  simulation_scenario?: "normal" | "drift" | "missing" | "poor_quality" | "outlier" | "mixed";
}

const headers = () => ({ ...getAuthHeaders() });
const jsonHeaders = () => ({ "Content-Type": "application/json", ...getAuthHeaders() });

export function fetchCanaryOverview() {
  return apiFetch<CanaryOverview>("/canary/overview", { headers: headers() });
}

export function fetchCanaryConnections() {
  return apiFetch<CanaryConnectionSummary[]>("/canary/connections?limit=200", {
    headers: headers(),
  });
}

export function fetchCanaryConnection(connectorId: string) {
  return apiFetch<CanaryConnection>(`/canary/connections/${connectorId}`, {
    headers: headers(),
  });
}

export function createCanaryConnection(payload: CreateCanaryConnectionInput) {
  return apiFetch<CanaryConnection>("/canary/connections", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(payload),
    timeoutMs: 30_000,
  });
}

export function testCanaryConnection(connectorId: string) {
  return apiFetch<CanaryTestResult>(`/canary/connections/${connectorId}/test`, {
    method: "POST",
    headers: headers(),
    timeoutMs: 30_000,
  });
}

export function discoverCanary(connectorId: string) {
  return apiFetch<CanaryDiscovery>(`/canary/connections/${connectorId}/discover`, {
    method: "POST",
    headers: headers(),
    timeoutMs: 120_000,
  });
}

export function fetchCanaryTags(
  connectorId: string,
  options: { selected?: boolean; search?: string; limit?: number; offset?: number } = {},
) {
  const params = new URLSearchParams();
  if (options.selected !== undefined) params.set("selected", String(options.selected));
  if (options.search) params.set("search", options.search);
  params.set("limit", String(options.limit ?? 500));
  params.set("offset", String(options.offset ?? 0));
  return apiFetch<CanaryTagPage>(`/canary/connections/${connectorId}/tags?${params}`, {
    headers: headers(),
  });
}

export function selectCanaryTags(
  connectorId: string,
  sourceTagIds: string[],
  selected: boolean,
  monitoringEnabled?: boolean,
) {
  return apiFetch<{ updated: number }>(`/canary/connections/${connectorId}/tags/select`, {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify({
      source_tag_ids: sourceTagIds,
      selected,
      monitoring_enabled: monitoringEnabled,
    }),
  });
}

export function updateCanaryMapping(
  connectorId: string,
  tagId: string,
  payload: {
    machine_id?: string | null;
    production_line_id?: string | null;
    monitoring_enabled?: boolean;
    expected_interval_seconds?: number;
    delayed_after_seconds?: number;
    stale_after_seconds?: number;
  },
) {
  return apiFetch<CanaryTag>(`/canary/connections/${connectorId}/tags/${tagId}/mapping`, {
    method: "PATCH",
    headers: jsonHeaders(),
    body: JSON.stringify(payload),
  });
}

export function autoMapCanary(connectorId: string) {
  return apiFetch<{ mapped: number; skipped: number }>(
    `/canary/connections/${connectorId}/mapping/auto`,
    { method: "POST", headers: headers() },
  );
}

export function fetchCanaryAssets(connectorId: string) {
  return apiFetch<CanaryAsset[]>(`/canary/connections/${connectorId}/assets`, {
    headers: headers(),
  });
}

export function runCanarySync(connectorId: string, startTime?: string, endTime?: string) {
  const params = new URLSearchParams();
  if (startTime) params.set("start_time", startTime);
  if (endTime) params.set("end_time", endTime);
  const query = params.toString();
  return apiFetch<CanarySyncResult>(
    `/canary/connections/${connectorId}/sync/run${query ? `?${query}` : ""}`,
    { method: "POST", headers: headers(), timeoutMs: 300_000 },
  );
}

export function fetchCanarySyncState(connectorId: string) {
  return apiFetch<CanarySyncState>(`/canary/connections/${connectorId}/sync`, {
    headers: headers(),
  });
}

export function updateCanarySyncState(
  connectorId: string,
  payload: {
    enabled?: boolean;
    live_enabled?: boolean;
    historical_window_hours?: number;
    live_interval_seconds?: number;
  },
) {
  return apiFetch<CanarySyncState>(`/canary/connections/${connectorId}/sync`, {
    method: "PATCH",
    headers: jsonHeaders(),
    body: JSON.stringify(payload),
  });
}

export function setCanarySyncPaused(connectorId: string, paused: boolean) {
  return apiFetch<CanarySyncState>(
    `/canary/connections/${connectorId}/sync/${paused ? "pause" : "resume"}`,
    { method: "POST", headers: headers() },
  );
}

export function previewCanaryData(
  connectorId: string,
  payload: {
    tags: string[];
    start_time?: string;
    end_time?: string;
    aggregate_name?: string;
    aggregate_interval?: string;
    max_size?: number;
  },
) {
  return apiFetch<CanaryData>(`/canary/connections/${connectorId}/preview`, {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(payload),
    timeoutMs: 60_000,
  });
}

export function fetchCanaryLatest(connectorId: string, tags: string[]) {
  return apiFetch<{ tags: string[]; data: Record<string, CanaryPoint[]>; simulated: boolean }>(
    `/canary/connections/${connectorId}/latest`,
    {
      method: "POST",
      headers: jsonHeaders(),
      body: JSON.stringify({ tags }),
      timeoutMs: 60_000,
    },
  );
}

export function startCanaryLive(
  connectorId: string,
  payload: { tags?: string[]; mode?: "AllValues" | "LastValue"; include_quality?: boolean },
) {
  return apiFetch<CanaryData & { tags: string[]; expires_at: string | null }>(
    `/canary/connections/${connectorId}/live/start`,
    {
      method: "POST",
      headers: jsonHeaders(),
      body: JSON.stringify(payload),
      timeoutMs: 60_000,
    },
  );
}

export function pollCanaryLive(connectorId: string) {
  return apiFetch<CanaryData & { tags: string[]; expires_at: string | null }>(
    `/canary/connections/${connectorId}/live/poll`,
    { method: "POST", headers: headers(), timeoutMs: 60_000 },
  );
}

export function stopCanaryLive(connectorId: string) {
  return apiFetch<null>(`/canary/connections/${connectorId}/live/stop`, {
    method: "POST",
    headers: headers(),
  });
}
