import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export type DataStatus = "ok" | "partial" | "no_data" | "stale" | "bad_quality" | "unavailable";
export type AlertSeverity = "info" | "low" | "medium" | "high" | "critical";
export type AlertStatus = "open" | "acknowledged" | "resolved" | "dismissed";
export type AlertType =
  | "threshold"
  | "ml_anomaly"
  | "data_quality"
  | "stale_reading"
  | "operational_rule";
export type TrendGranularity = "hour" | "shift" | "day" | "week";
export type ProductionMetricKey =
  | "production_count"
  | "temperature"
  | "pressure"
  | "motor_current"
  | "vibration"
  | "cycle_time"
  | "good_count"
  | "scrap_count";
export type ReportType =
  | "daily_production"
  | "shift_performance"
  | "machine_performance"
  | "downtime"
  | "anomaly"
  | "investigation_summary";

export interface ProductionMetric {
  metric: string;
  label: string;
  tag_id: string;
  tag_key: string;
  tag_name: string;
  unit: string | null;
  value: number | null;
  value_text: string | null;
  quality: string;
  recorded_at: string | null;
  source: string | null;
  data_origin: string | null;
  aggregation: string;
  is_stale: boolean;
  status: DataStatus;
  detail: string | null;
}

export interface MachineMonitor {
  id: string;
  code: string;
  name: string;
  machine_type: string;
  status: string;
  production_line_id: string | null;
  production_line_name: string | null;
  metrics: Record<string, ProductionMetric>;
  readings: ProductionMetric[];
  quality_summary: Record<string, number>;
  last_updated: string | null;
  data_status: DataStatus;
  data_detail: string | null;
}

export interface ProductionValue {
  key: string;
  label: string;
  value: number | null;
  unit: string | null;
  status: DataStatus;
  detail: string | null;
  target_value: number | null;
  achievement_percent: number | null;
  sample_count: number;
  source_timestamp: string | null;
}

export interface ProductionLineMonitor {
  id: string;
  code: string;
  name: string;
  site: string | null;
  status: string;
  machine_count: number;
  running_count: number;
  output: ProductionValue;
  utilization: ProductionValue;
  downtime: ProductionValue;
  active_alerts: number;
  data_status: DataStatus;
}

export interface ProductionAlert {
  id: string;
  organization_id: string;
  rule_id: string | null;
  alert_type: AlertType;
  severity: AlertSeverity;
  status: AlertStatus;
  source: string;
  machine_id: string | null;
  machine_name: string | null;
  production_line_id: string | null;
  production_line_name: string | null;
  tag_id: string | null;
  tag_key: string | null;
  tag_name: string | null;
  metric_key: string | null;
  title: string;
  description: string | null;
  observed_value: number | null;
  observed_text: string | null;
  threshold_value: number | null;
  threshold_low: number | null;
  threshold_high: number | null;
  baseline_value: number | null;
  unit: string | null;
  source_timestamp: string | null;
  detected_at: string;
  acknowledged_at: string | null;
  assigned_employee_id: string | null;
  maintenance_task_id: string | null;
  copilot_investigation_id: string | null;
  resolved_at: string | null;
  resolution_note: string | null;
  created_at: string;
}

export interface ProductionKpi {
  key: string;
  label: string;
  value: number | null;
  display_value: string;
  unit: string | null;
  target_value: number | null;
  status: DataStatus;
  tone: "ok" | "warning" | "critical" | "neutral" | string;
  detail: string | null;
}

export interface RecentAnomaly {
  id: string;
  source: string;
  machine_id: string | null;
  machine_name: string | null;
  sensor_name: string | null;
  finding_type: string;
  severity: string;
  score: number | null;
  detected_at: string;
  status: string;
  synthetic: boolean;
  detail: string | null;
}

export interface TrendPoint {
  bucket_start: string;
  bucket_end: string;
  label: string;
  value: number | null;
  sample_count: number;
  status: DataStatus;
}

export interface TrendSeries {
  key: string;
  label: string;
  metric: string;
  unit: string | null;
  aggregation: string;
  granularity: TrendGranularity;
  points: TrendPoint[];
  status: DataStatus;
  detail: string | null;
}

export interface TrendResponse {
  start: string;
  end: string;
  granularity: TrendGranularity;
  series: TrendSeries[];
}

export interface ProductionDashboard {
  generated_at: string;
  period_start: string;
  period_end: string;
  kpis: ProductionKpi[];
  machines: MachineMonitor[];
  lines: ProductionLineMonitor[];
  active_alerts: ProductionAlert[];
  recent_anomalies: RecentAnomaly[];
  output_trend: TrendSeries | null;
  report_types: string[];
}

export interface ProductionHealth {
  generated_at: string;
  line_count: number;
  machine_count: number;
  tag_count: number;
  readings_last_hour: number;
  stale_tag_count: number;
  open_alert_count: number;
  data_status: DataStatus;
  detail: string | null;
}

export interface ProductionTarget {
  id: string;
  organization_id: string;
  production_line_id: string | null;
  machine_id: string | null;
  metric_key: string;
  period: string;
  shift_code: string | null;
  target_value: number;
  unit: string | null;
  effective_from: string | null;
  effective_to: string | null;
  is_active: boolean;
  created_at: string;
}

export interface ProductionReport {
  id: string;
  organization_id: string;
  report_type: ReportType;
  title: string;
  production_line_id: string | null;
  machine_id: string | null;
  investigation_id: string | null;
  period_start: string;
  period_end: string;
  status: string;
  payload_json: Record<string, unknown>;
  generated_by_user_id: string | null;
  generated_at: string;
  created_at: string;
}

interface RangeQuery {
  start?: string;
  end?: string;
  production_line_id?: string;
  [key: string]: string | undefined;
}

function queryString(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") {
      search.set(key, String(value));
    }
  }
  const value = search.toString();
  return value ? `?${value}` : "";
}

export async function fetchProductionDashboard(
  params: RangeQuery = {},
): Promise<ProductionDashboard> {
  return apiFetch<ProductionDashboard>(`/production/dashboard${queryString(params)}`, {
    headers: getAuthHeaders(),
  });
}

export async function fetchProductionHealth(): Promise<ProductionHealth> {
  return apiFetch<ProductionHealth>("/production/health", { headers: getAuthHeaders() });
}

export async function fetchProductionMachines(
  params: { machine_id?: string; production_line_id?: string } = {},
): Promise<MachineMonitor[]> {
  return apiFetch<MachineMonitor[]>(`/production/machines${queryString(params)}`, {
    headers: getAuthHeaders(),
  });
}

export async function fetchProductionTrends(params: {
  granularity: TrendGranularity;
  metric?: ProductionMetricKey | string;
  start?: string;
  end?: string;
  production_line_id?: string;
  machine_id?: string;
}): Promise<TrendResponse> {
  return apiFetch<TrendResponse>(`/production/trends${queryString(params)}`, {
    headers: getAuthHeaders(),
  });
}

export async function fetchProductionAlerts(
  params: {
    status?: AlertStatus;
    severity?: AlertSeverity;
    alert_type?: AlertType;
    machine_id?: string;
    production_line_id?: string;
    limit?: number;
  } = {},
): Promise<ProductionAlert[]> {
  return apiFetch<ProductionAlert[]>(`/production/alerts${queryString(params)}`, {
    headers: getAuthHeaders(),
  });
}

export async function evaluateProductionAlerts(): Promise<{
  evaluated: number;
  created: number;
  alerts: ProductionAlert[];
}> {
  return apiFetch("/production/alerts/evaluate", {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function acknowledgeProductionAlert(alertId: string): Promise<ProductionAlert> {
  return apiFetch<ProductionAlert>(`/production/alerts/${alertId}/acknowledge`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function resolveProductionAlert(
  alertId: string,
  resolutionNote?: string,
): Promise<ProductionAlert> {
  return apiFetch<ProductionAlert>(`/production/alerts/${alertId}/resolve`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify({ resolution_note: resolutionNote ?? null }),
  });
}

export async function createAlertMaintenanceTask(
  alertId: string,
  input: { title?: string; description?: string } = {},
): Promise<{ id: string; title: string; status: string; category: string | null }> {
  return apiFetch(`/production/alerts/${alertId}/maintenance-task`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(input),
  });
}

export async function fetchProductionTargets(): Promise<ProductionTarget[]> {
  return apiFetch<ProductionTarget[]>("/production/targets", { headers: getAuthHeaders() });
}

export async function createProductionTarget(input: {
  production_line_id?: string;
  machine_id?: string;
  metric_key?: string;
  period?: "hourly" | "shift" | "daily" | "weekly";
  shift_code?: string;
  target_value: number;
  unit?: string;
}): Promise<ProductionTarget> {
  return apiFetch<ProductionTarget>("/production/targets", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(input),
  });
}

export async function fetchProductionReports(reportType?: ReportType): Promise<ProductionReport[]> {
  return apiFetch<ProductionReport[]>(`/production/reports${queryString({ report_type: reportType })}`, {
    headers: getAuthHeaders(),
  });
}

export async function generateProductionReport(input: {
  report_type: ReportType;
  period_start: string;
  period_end: string;
  production_line_id?: string;
  machine_id?: string;
}): Promise<ProductionReport> {
  return apiFetch<ProductionReport>("/production/reports", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(input),
  });
}

export async function fetchProductionReport(reportId: string): Promise<ProductionReport> {
  return apiFetch<ProductionReport>(`/production/reports/${reportId}`, {
    headers: getAuthHeaders(),
  });
}
