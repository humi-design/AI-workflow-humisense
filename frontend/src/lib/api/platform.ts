import { apiFetch } from "./client";
import { getAccessToken, getStepUpToken } from "./session";

export type PlatformAction = "suspend" | "archive" | "activate" | "reactivate";

export interface PlatformOrganization {
  id: string;
  name: string;
  slug: string;
  status: "active" | "suspended" | "archived";
  is_active: boolean;
  archived_at: string | null;
  created_at: string;
}

function authHeaders(): Record<string, string> {
  return { Authorization: `Bearer ${getAccessToken() ?? ""}` };
}

export async function fetchPlatformOrganizations(): Promise<PlatformOrganization[]> {
  return apiFetch<PlatformOrganization[]>("/platform/organizations", {
    headers: authHeaders(),
  });
}

export async function transitionPlatformOrganization(input: {
  organizationId: string;
  action: PlatformAction;
  reason?: string;
}): Promise<PlatformOrganization> {
  return apiFetch<PlatformOrganization>(
    `/platform/organizations/${input.organizationId}/${input.action}`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...authHeaders(),
        "X-Step-Up-Token": getStepUpToken() ?? "",
      },
      body: JSON.stringify({ reason: input.reason || null }),
    },
  );
}
