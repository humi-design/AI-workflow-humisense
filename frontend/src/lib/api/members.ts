import { apiFetch } from "./client";
import type { AuthMembership, Invitation } from "./auth";
import { getAuthHeaders } from "./session";

function jsonHeaders(): Record<string, string> {
  return { "Content-Type": "application/json", Accept: "application/json", ...getAuthHeaders() };
}

export interface Role {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  description: string | null;
  is_system: boolean;
  created_at: string;
  updated_at: string;
}

export type MemberStatus = "active" | "invited" | "suspended" | "removed";

export async function listMembers(): Promise<AuthMembership[]> {
  return apiFetch<AuthMembership[]>("/organizations/current/members", {
    headers: getAuthHeaders(),
  });
}

export async function updateMember(
  membershipId: string,
  status: MemberStatus,
): Promise<AuthMembership> {
  return apiFetch<AuthMembership>(`/organizations/current/members/${membershipId}`, {
    method: "PATCH",
    headers: jsonHeaders(),
    body: JSON.stringify({ status }),
  });
}

export async function removeMember(membershipId: string): Promise<AuthMembership> {
  return apiFetch<AuthMembership>(`/organizations/current/members/${membershipId}`, {
    method: "DELETE",
    headers: getAuthHeaders(),
  });
}

export async function unlockMember(membershipId: string): Promise<AuthMembership> {
  return apiFetch<AuthMembership>(`/organizations/current/members/${membershipId}/unlock`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function resetMemberMfa(membershipId: string): Promise<AuthMembership> {
  return apiFetch<AuthMembership>(`/organizations/current/members/${membershipId}/mfa-reset`, {
    method: "POST",
    headers: getAuthHeaders(),
  });
}

export async function memberPermissions(membershipId: string): Promise<string[]> {
  return apiFetch<string[]>(`/organizations/current/members/${membershipId}/permissions`, {
    headers: getAuthHeaders(),
  });
}

export async function listRoles(): Promise<Role[]> {
  return apiFetch<Role[]>("/roles", { headers: getAuthHeaders() });
}

export async function assignMemberRole(
  membershipId: string,
  roleId: string,
): Promise<AuthMembership> {
  return apiFetch<AuthMembership>(`/organizations/current/members/${membershipId}/roles`, {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify({ role_id: roleId }),
  });
}

export async function removeMemberRole(
  membershipId: string,
  roleId: string,
): Promise<AuthMembership> {
  return apiFetch<AuthMembership>(
    `/organizations/current/members/${membershipId}/roles/${roleId}`,
    { method: "DELETE", headers: getAuthHeaders() },
  );
}

export async function listInvitations(): Promise<Invitation[]> {
  return apiFetch<Invitation[]>("/organizations/current/invitations", {
    headers: getAuthHeaders(),
  });
}

export async function resendInvitation(invitationId: string): Promise<Invitation> {
  return apiFetch<Invitation>(
    `/organizations/current/invitations/${invitationId}/resend`,
    { method: "POST", headers: getAuthHeaders() },
  );
}

export async function revokeInvitation(invitationId: string): Promise<Invitation> {
  return apiFetch<Invitation>(
    `/organizations/current/invitations/${invitationId}/revoke`,
    { method: "POST", headers: getAuthHeaders() },
  );
}
