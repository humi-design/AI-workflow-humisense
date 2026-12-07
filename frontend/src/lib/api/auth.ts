import { apiFetch } from "./client";
import {
  getAccessToken,
  getCsrfToken,
  getStepUpToken,
  setAccessToken,
  setCsrfToken,
  setStepUpToken,
} from "./session";

export interface AuthUser {
  id: string;
  organization_id: string;
  email: string;
  full_name: string | null;
  is_active: boolean;
  is_superuser: boolean;
  email_verified_at: string | null;
  last_login_at: string | null;
  created_at: string;
}

export interface AuthOrganization {
  id: string;
  name: string;
  slug: string;
  is_active: boolean;
  status: "active" | "suspended" | "archived";
  mfa_required: boolean;
  brand_name: string | null;
  brand_primary_color: string | null;
  brand_logo_url: string | null;
  smtp_enabled: boolean;
  smtp_host: string | null;
  smtp_port: number;
  smtp_username: string | null;
  smtp_use_tls: boolean;
  smtp_use_ssl: boolean;
  smtp_configured: boolean;
  email_from_address: string | null;
  email_from_name: string | null;
  archived_at: string | null;
  created_at: string;
}

export interface AuthMembership {
  id: string;
  organization_id: string;
  organization_name: string;
  organization_slug: string;
  user_id: string;
  email: string;
  full_name: string | null;
  status: "active" | "invited" | "suspended" | "removed";
  joined_at: string;
  roles: string[];
  permissions: string[];
}

export interface AuthBundle {
  access_token: string;
  token_type: string;
  expires_in: number;
  csrf_token: string;
  session_id: string;
  user: AuthUser;
  organization: AuthOrganization;
  memberships: AuthMembership[];
  roles: string[];
  permissions: string[];
  email_status: string | null;
  email_outbox_id: string | null;
  mfa_enabled: boolean;
  mfa_enrollment_required: boolean;
}

export interface MfaChallenge {
  mfa_required: true;
  mfa_token: string;
  expires_in: number;
  user: AuthUser;
  organization: AuthOrganization;
  mfa_enrollment_required: boolean;
}

export interface MeResponse {
  user: AuthUser;
  organization: AuthOrganization;
  memberships: AuthMembership[];
  roles: string[];
  permissions: string[];
  session_id: string;
  mfa_enabled: boolean;
  mfa_required: boolean;
}

export interface LoginInput {
  email: string;
  password: string;
  organization_slug?: string;
}

export interface RegisterInput {
  organization_name: string;
  organization_slug: string;
  email: string;
  password: string;
  full_name?: string;
}

export interface Invitation {
  id: string;
  organization_id: string;
  email: string;
  role_id: string | null;
  status: string;
  expires_at: string;
  created_at: string;
  email_status: string | null;
  email_outbox_id: string | null;
}

function jsonHeaders(): Record<string, string> {
  return { "Content-Type": "application/json", Accept: "application/json" };
}

function csrfHeaders(): Record<string, string> {
  const token = getCsrfToken();
  return token ? { "X-CSRF-Token": token } : {};
}

function store(bundle: AuthBundle): AuthBundle {
  setAccessToken(bundle.access_token);
  setCsrfToken(bundle.csrf_token);
  return bundle;
}

export async function login(input: LoginInput): Promise<AuthBundle | MfaChallenge> {
  const result = await apiFetch<AuthBundle | MfaChallenge>("/auth/login", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(input),
  });
  if ("mfa_token" in result) {
    return result;
  }
  return store(result);
}

export async function verifyMfa(input: {
  mfa_token: string;
  code?: string;
  recovery_code?: string;
}): Promise<AuthBundle> {
  const bundle = await apiFetch<AuthBundle>("/auth/mfa/verify", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(input),
  });
  return store(bundle);
}

export interface MfaStatus {
  enabled: boolean;
  pending: boolean;
  enabled_at: string | null;
}

export interface MfaEnrollment {
  secret: string;
  otpauth_uri: string;
}

export async function fetchMfaStatus(): Promise<MfaStatus> {
  return apiFetch<MfaStatus>("/auth/mfa/status", {
    headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
  });
}

export async function enrollMfa(password: string): Promise<MfaEnrollment> {
  return apiFetch<MfaEnrollment>("/auth/mfa/enroll", {
    method: "POST",
    headers: { ...jsonHeaders(), Authorization: `Bearer ${getAccessToken() ?? ""}` },
    body: JSON.stringify({ password }),
  });
}

export async function activateMfa(code: string): Promise<{ recovery_codes: string[] }> {
  return apiFetch<{ recovery_codes: string[] }>("/auth/mfa/activate", {
    method: "POST",
    headers: { ...jsonHeaders(), Authorization: `Bearer ${getAccessToken() ?? ""}` },
    body: JSON.stringify({ code }),
  });
}

export async function disableMfa(input: {
  password: string;
  code: string;
  recovery_code?: string;
}): Promise<void> {
  await apiFetch<{ message: string }>("/auth/mfa/disable", {
    method: "POST",
    headers: { ...jsonHeaders(), Authorization: `Bearer ${getAccessToken() ?? ""}` },
    body: JSON.stringify(input),
  });
}

export async function regenerateRecoveryCodes(input: {
  password: string;
  code: string;
  recovery_code?: string;
}): Promise<{ recovery_codes: string[] }> {
  return apiFetch<{ recovery_codes: string[] }>("/auth/mfa/recovery-codes/regenerate", {
    method: "POST",
    headers: { ...jsonHeaders(), Authorization: `Bearer ${getAccessToken() ?? ""}` },
    body: JSON.stringify(input),
  });
}

export interface AuthSessionSummary {
  id: string;
  organization_id: string;
  user_id: string;
  status: string;
  ip_address: string | null;
  user_agent: string | null;
  created_at: string;
  last_used_at: string | null;
  expires_at: string;
  revoked_at: string | null;
  revoked_reason: string | null;
}

export interface Passkey {
  id: string;
  name: string;
  transports: string[];
  created_at: string;
  last_used_at: string | null;
}

export interface PasskeyOptions {
  challenge_id: string;
  options: Record<string, unknown>;
}

export interface PasskeyLoginOptions extends PasskeyOptions {
  organization_name: string;
}

export interface EmailOutboxItem {
  id: string;
  recipient_email: string;
  template: string;
  subject: string;
  status: "pending" | "processing" | "sent" | "failed";
  attempts: number;
  max_attempts: number;
  next_attempt_at: string;
  created_at: string;
  sent_at: string | null;
  failed_at: string | null;
  last_error: string | null;
  provider_message_id: string | null;
}

export interface EmailOutboxStats {
  pending: number;
  processing: number;
  sent: number;
  failed: number;
  total: number;
}

export interface EmailSettingsInput {
  smtp_enabled?: boolean;
  smtp_host?: string | null;
  smtp_port?: number;
  smtp_username?: string | null;
  smtp_password?: string;
  clear_smtp_password?: boolean;
  smtp_use_tls?: boolean;
  smtp_use_ssl?: boolean;
  email_from_address?: string | null;
  email_from_name?: string | null;
  brand_name?: string | null;
  brand_primary_color?: string | null;
  brand_logo_url?: string | null;
}

export interface EmailDelivery {
  id: string;
  template: string;
  status: "pending" | "processing" | "sent" | "failed";
  attempts: number;
  created_at: string;
  sent_at: string | null;
  failed_at: string | null;
  delivery_failed: boolean;
}

export async function fetchEmailDelivery(id: string): Promise<EmailDelivery> {
  return apiFetch<EmailDelivery>(`/auth/email-delivery/${id}`, {
    headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
  });
}

export async function register(input: RegisterInput): Promise<AuthBundle> {
  const bundle = await apiFetch<AuthBundle>("/auth/register", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(input),
  });
  return store(bundle);
}

export async function refreshSession(): Promise<AuthBundle> {
  const bundle = await apiFetch<AuthBundle>("/auth/refresh", {
    method: "POST",
    headers: csrfHeaders(),
  });
  return store(bundle);
}

export async function logoutSession(): Promise<void> {
  await apiFetch<{ message: string }>("/auth/logout", {
    method: "POST",
    headers: { ...csrfHeaders(), Authorization: `Bearer ${getAccessToken() ?? ""}` },
  });
  setAccessToken(null);
  setCsrfToken(null);
}

export async function fetchMe(): Promise<MeResponse> {
  return apiFetch<MeResponse>("/auth/me", {
    headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
  });
}

export async function switchOrganization(organizationId: string): Promise<AuthBundle> {
  const bundle = await apiFetch<AuthBundle>("/auth/switch-organization", {
    method: "POST",
    headers: {
      ...jsonHeaders(),
      Authorization: `Bearer ${getAccessToken() ?? ""}`,
    },
    body: JSON.stringify({ organization_id: organizationId }),
  });
  return store(bundle);
}

export async function inviteMember(email: string, roleId?: string): Promise<Invitation> {
  return apiFetch<Invitation>("/organizations/current/invitations", {
    method: "POST",
    headers: {
      ...jsonHeaders(),
      Authorization: `Bearer ${getAccessToken() ?? ""}`,
    },
    body: JSON.stringify({ email, role_id: roleId ?? null }),
  });
}

export async function acceptInvitation(input: {
  token: string;
  password?: string;
  full_name?: string;
}): Promise<AuthBundle> {
  const bundle = await apiFetch<AuthBundle>("/auth/invitations/accept", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(input),
  });
  return store(bundle);
}

export async function requestPasswordReset(email: string): Promise<void> {
  await apiFetch<{ message: string }>("/auth/password-reset/request", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify({ email }),
  });
}

export async function confirmPasswordReset(token: string, newPassword: string): Promise<void> {
  await apiFetch<{ message: string }>("/auth/password-reset/confirm", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify({ token, new_password: newPassword }),
  });
}

export async function fetchSessions(): Promise<AuthSessionSummary[]> {
  return apiFetch<AuthSessionSummary[]>("/auth/sessions", {
    headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
  });
}

export async function revokeSession(sessionId: string): Promise<void> {
  await apiFetch<{ message: string }>(`/auth/sessions/${sessionId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
  });
}

export async function stepUp(input: {
  password: string;
  code?: string;
  recovery_code?: string;
}): Promise<string> {
  const result = await apiFetch<{ step_up_token: string; expires_in: number }>(
    "/auth/step-up",
    {
      method: "POST",
      headers: { ...jsonHeaders(), Authorization: `Bearer ${getAccessToken() ?? ""}` },
      body: JSON.stringify(input),
    },
  );
  setStepUpToken(result.step_up_token);
  return result.step_up_token;
}

function stepUpHeaders(): Record<string, string> {
  const token = getStepUpToken();
  return token ? { "X-Step-Up-Token": token } : {};
}

export async function fetchPasskeys(): Promise<Passkey[]> {
  return apiFetch<Passkey[]>("/auth/passkeys", {
    headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
  });
}

export async function startPasskeyRegistration(password: string): Promise<PasskeyOptions> {
  return apiFetch<PasskeyOptions>("/auth/passkeys/register/options", {
    method: "POST",
    headers: { ...jsonHeaders(), Authorization: `Bearer ${getAccessToken() ?? ""}` },
    body: JSON.stringify({ password }),
  });
}

export async function finishPasskeyRegistration(input: {
  challenge_id: string;
  credential: Record<string, unknown>;
  name: string;
}): Promise<Passkey> {
  return apiFetch<Passkey>("/auth/passkeys/register/verify", {
    method: "POST",
    headers: { ...jsonHeaders(), Authorization: `Bearer ${getAccessToken() ?? ""}` },
    body: JSON.stringify(input),
  });
}

export async function deletePasskey(passkeyId: string, password: string): Promise<void> {
  await apiFetch<{ message: string }>(`/auth/passkeys/${passkeyId}`, {
    method: "DELETE",
    headers: {
      ...jsonHeaders(),
      Authorization: `Bearer ${getAccessToken() ?? ""}`,
    },
    body: JSON.stringify({ password }),
  });
}

export async function startPasskeyLogin(input: {
  email: string;
  organization_slug?: string;
}): Promise<PasskeyLoginOptions> {
  return apiFetch<PasskeyLoginOptions>("/auth/passkeys/login/options", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(input),
  });
}

export async function finishPasskeyLogin(input: {
  challenge_id: string;
  credential: Record<string, unknown>;
}): Promise<AuthBundle> {
  const bundle = await apiFetch<AuthBundle>("/auth/passkeys/login/verify", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify(input),
  });
  return store(bundle);
}

export async function updateCurrentOrganization(payload: {
  name?: string;
  brand_name?: string;
  brand_primary_color?: string;
  brand_logo_url?: string;
  mfa_required?: boolean;
}): Promise<AuthOrganization> {
  return apiFetch<AuthOrganization>("/organizations/current", {
    method: "PATCH",
    headers: {
      ...jsonHeaders(),
      Authorization: `Bearer ${getAccessToken() ?? ""}`,
    },
    body: JSON.stringify(payload),
  });
}

export async function fetchOrganizationEmailSettings(): Promise<AuthOrganization> {
  return apiFetch<AuthOrganization>("/organizations/current", {
    headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
  });
}

export async function updateOrganizationEmailSettings(
  input: EmailSettingsInput,
): Promise<AuthOrganization> {
  return apiFetch<AuthOrganization>("/organizations/current/email", {
    method: "PUT",
    headers: {
      ...jsonHeaders(),
      ...stepUpHeaders(),
      Authorization: `Bearer ${getAccessToken() ?? ""}`,
    },
    body: JSON.stringify(input),
  });
}

export async function fetchEmailOutbox(): Promise<EmailOutboxItem[]> {
  return apiFetch<EmailOutboxItem[]>("/organizations/current/email/outbox", {
    headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
  });
}

export async function fetchEmailOutboxStats(): Promise<EmailOutboxStats> {
  return apiFetch<EmailOutboxStats>("/organizations/current/email/stats", {
    headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
  });
}

export async function retryEmailOutbox(id: string): Promise<EmailOutboxItem> {
  return apiFetch<EmailOutboxItem>(`/organizations/current/email/outbox/${id}/retry`, {
    method: "POST",
    headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
  });
}

export async function requestEmailVerification(): Promise<void> {
  await apiFetch<{ message: string }>("/auth/email-verification/request", {
    method: "POST",
    headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
  });
}

export async function confirmEmailVerification(token: string): Promise<void> {
  await apiFetch<{ message: string }>("/auth/email-verification/confirm", {
    method: "POST",
    headers: jsonHeaders(),
    body: JSON.stringify({ token }),
  });
}
