import { apiFetch } from "./client";
import type { HealthSummaryResponse, LivenessResponse, ServiceMeta } from "./types";

export const systemKeys = {
  health: ["system", "health"] as const,
  liveness: ["system", "liveness"] as const,
  meta: ["system", "meta"] as const,
};

export async function fetchHealthSummary(): Promise<HealthSummaryResponse> {
  // A 503 body still carries the readiness payload, so it is not an error here.
  return apiFetch<HealthSummaryResponse>("/health", { allowStatuses: [503] });
}

export async function fetchLiveness(): Promise<LivenessResponse> {
  return apiFetch<LivenessResponse>("/health/live");
}

export async function fetchServiceMeta(): Promise<ServiceMeta> {
  return apiFetch<ServiceMeta>("/meta");
}
