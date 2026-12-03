export type ComponentStatus = "ok" | "unavailable";

export interface ComponentHealth {
  status: ComponentStatus;
  latency_ms: number | null;
  detail: string | null;
}

export interface LivenessResponse {
  status: "ok";
  service: string;
  version: string;
  environment: string;
  timestamp: string;
  uptime_seconds: number;
}

export interface ReadinessResponse {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
  timestamp: string;
  checks: Record<string, ComponentHealth>;
}

export interface HealthSummaryResponse extends ReadinessResponse {
  uptime_seconds: number;
}

export interface ServiceMeta {
  name: string;
  version: string;
  environment: string;
  api_prefix: string;
  modules: string[];
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details: unknown;
    request_id: string | null;
  };
}
