/* eslint-disable react-refresh/only-export-components */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import {
  fetchMe,
  login as loginRequest,
  logoutSession,
  refreshSession,
  register as registerRequest,
  switchOrganization as switchOrganizationRequest,
  verifyMfa as verifyMfaRequest,
  type AuthBundle,
  type AuthMembership,
  type AuthOrganization,
  type AuthUser,
  type LoginInput,
  type MfaChallenge,
  type RegisterInput,
} from "@/lib/api/auth";
import { setAccessToken, setCsrfToken, setStepUpToken } from "@/lib/api/session";
import { signInWithPasskey } from "@/lib/passkeys";
import { publishLogout, subscribeToLogout } from "@/lib/session-channel";

export type AuthStatus = "loading" | "authenticated" | "unauthenticated";

export interface AuthSession {
  user: AuthUser;
  organization: AuthOrganization;
  memberships: AuthMembership[];
  roles: string[];
  permissions: string[];
  sessionId: string;
  expiresAt: number;
  mfaEnabled: boolean;
  mfaEnrollmentRequired: boolean;
}

interface AuthContextValue {
  status: AuthStatus;
  session: AuthSession | null;
  error: string | null;
  login: (input: LoginInput) => Promise<MfaChallenge | null>;
  loginWithPasskey: (email: string, organizationSlug?: string) => Promise<void>;
  verifyMfa: (input: {
    mfa_token: string;
    code?: string;
    recovery_code?: string;
  }) => Promise<void>;
  register: (input: RegisterInput) => Promise<AuthBundle>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
  switchOrganization: (organizationId: string) => Promise<void>;
  me: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

// StrictMode mounts effects twice in development. Share one refresh request so
// two boots cannot rotate the same refresh token concurrently.
let bootstrapPromise: Promise<AuthBundle> | null = null;

function bootstrapSession(): Promise<AuthBundle> {
  bootstrapPromise ??= refreshSession();
  return bootstrapPromise;
}

function toSession(bundle: AuthBundle): AuthSession {
  return {
    user: bundle.user,
    organization: bundle.organization,
    memberships: bundle.memberships,
    roles: bundle.roles,
    permissions: bundle.permissions,
    sessionId: bundle.session_id,
    expiresAt: Date.now() + bundle.expires_in * 1000,
    mfaEnabled: bundle.mfa_enabled,
    mfaEnrollmentRequired: bundle.mfa_enrollment_required,
  };
}

function messageFor(error: unknown): string {
  return error instanceof Error ? error.message : "Authentication failed.";
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [session, setSession] = useState<AuthSession | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(
    () =>
      subscribeToLogout(() => {
        setAccessToken(null);
        setCsrfToken(null);
        setStepUpToken(null);
        setSession(null);
        setStatus("unauthenticated");
      }),
    [],
  );

  useEffect(() => {
    let active = true;
    bootstrapSession()
      .then((bundle) => {
        if (!active) return;
        setSession(toSession(bundle));
        setStatus("authenticated");
      })
      .catch(() => {
        if (!active) return;
        setAccessToken(null);
        setCsrfToken(null);
        setStepUpToken(null);
        setSession(null);
        setStatus("unauthenticated");
      });
    return () => {
      active = false;
    };
  }, []);

  const login = useCallback(async (input: LoginInput) => {
    setError(null);
    const result = await loginRequest(input);
    if ("mfa_token" in result) {
      return result;
    }
    setStepUpToken(null);
    setSession(toSession(result));
    setStatus("authenticated");
    return null;
  }, []);

  const loginWithPasskey = useCallback(
    async (email: string, organizationSlug?: string) => {
      setError(null);
      const bundle = await signInWithPasskey(email, organizationSlug);
      setStepUpToken(null);
      setSession(toSession(bundle));
      setStatus("authenticated");
    },
    [],
  );

  const verifyMfa = useCallback(
    async (input: { mfa_token: string; code?: string; recovery_code?: string }) => {
      setError(null);
      const bundle = await verifyMfaRequest(input);
      setStepUpToken(null);
      setSession(toSession(bundle));
      setStatus("authenticated");
    },
    [],
  );

  const register = useCallback(async (input: RegisterInput) => {
    setError(null);
    const bundle = await registerRequest(input);
    setStepUpToken(null);
    setSession(toSession(bundle));
    setStatus("authenticated");
    return bundle;
  }, []);

  const logout = useCallback(async () => {
    try {
      await logoutSession();
    } catch {
      setAccessToken(null);
      setCsrfToken(null);
    } finally {
      setStepUpToken(null);
      setSession(null);
      setStatus("unauthenticated");
      publishLogout();
    }
  }, []);

  const refresh = useCallback(async () => {
    try {
      const bundle = await refreshSession();
      setSession(toSession(bundle));
      setStatus("authenticated");
      setError(null);
    } catch (caught) {
      setError(messageFor(caught));
      setStepUpToken(null);
      setSession(null);
      setStatus("unauthenticated");
      throw caught;
    }
  }, []);

  useEffect(() => {
    if (status !== "authenticated" || !session) {
      return;
    }
    const delay = Math.max(30_000, session.expiresAt - Date.now() - 60_000);
    const timer = window.setTimeout(() => {
      void refresh().catch(() => undefined);
    }, delay);
    return () => window.clearTimeout(timer);
  }, [refresh, session, status]);

  const switchOrganization = useCallback(async (organizationId: string) => {
    const bundle = await switchOrganizationRequest(organizationId);
    setSession(toSession(bundle));
    setStatus("authenticated");
  }, []);

  const me = useCallback(async () => {
    const current = await fetchMe();
    setSession({
      user: current.user,
      organization: current.organization,
      memberships: current.memberships,
      roles: current.roles,
      permissions: current.permissions,
      sessionId: current.session_id,
      expiresAt: Date.now() + 15 * 60 * 1000,
      mfaEnabled: current.mfa_enabled,
      mfaEnrollmentRequired: current.mfa_required && !current.mfa_enabled,
    });
  }, []);

  const value = useMemo(
    () => ({
      status,
      session,
      error,
      login,
      loginWithPasskey,
      verifyMfa,
      register,
      logout,
      refresh,
      switchOrganization,
      me,
    }),
    [
      error,
      login,
      loginWithPasskey,
      logout,
      me,
      refresh,
      register,
      session,
      status,
      switchOrganization,
      verifyMfa,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue & { me: () => Promise<void> } {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context as AuthContextValue & { me: () => Promise<void> };
}
