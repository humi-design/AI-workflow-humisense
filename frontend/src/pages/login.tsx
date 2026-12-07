import {
  ArrowRight,
  Factory,
  Fingerprint,
  KeyRound,
  LockKeyhole,
  Mail,
  ShieldCheck,
} from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import type { MfaChallenge } from "@/lib/api/auth";
import { passkeysSupported } from "@/lib/passkeys";
import { useAuth } from "@/providers/auth-provider";

export function AuthFrame({
  title,
  description,
  children,
  footer,
}: {
  title: string;
  description: string;
  children: ReactNode;
  footer: ReactNode;
}) {
  return (
    <div className="grid min-h-screen bg-background lg:grid-cols-[1.1fr_0.9fr]">
      <section className="relative hidden overflow-hidden border-r bg-sidebar p-10 text-sidebar-foreground lg:flex lg:flex-col lg:justify-between">
        <div className="flex items-center gap-3">
          <span className="relative flex size-10 items-center justify-center border border-sidebar-border bg-sidebar-accent">
            <span className="font-display text-xs font-bold tracking-[-0.08em]">HS</span>
            <span className="absolute -right-px -top-px size-2 bg-sidebar-primary" />
          </span>
          <div>
            <p className="font-display text-sm font-semibold">Humisense</p>
            <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-sidebar-foreground/45">
              Industrial AI OS
            </p>
          </div>
        </div>
        <div className="max-w-md">
          <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-sidebar-primary">
            Secure operations workspace
          </p>
          <h1 className="mt-4 font-display text-4xl font-semibold leading-tight tracking-[-0.04em]">
            One operating picture for every plant decision.
          </h1>
          <p className="mt-4 text-sm leading-6 text-sidebar-foreground/60">
            Work, assets, approvals and AI agents share one tenant-scoped system of record.
            Access is derived from signed sessions and organization membership — never from a
            browser-supplied tenant identifier.
          </p>
        </div>
        <div className="flex items-center gap-2 font-mono text-[9px] uppercase tracking-[0.14em] text-sidebar-foreground/40">
          <Factory className="size-3.5" aria-hidden="true" />
          Modular monolith · API v1
        </div>
      </section>

      <main className="flex items-center justify-center px-5 py-10 sm:px-8">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex items-center gap-3 lg:hidden">
            <span className="flex size-9 items-center justify-center border bg-foreground font-display text-[11px] font-bold text-background">
              HS
            </span>
            <span className="font-display text-sm font-semibold">Humisense Brain</span>
          </div>
          <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted-foreground">
            {title}
          </p>
          <h2 className="mt-2 font-display text-2xl font-semibold tracking-[-0.03em]">
            {description}
          </h2>
          <div className="mt-7">{children}</div>
          <div className="mt-6 text-center text-xs text-muted-foreground">{footer}</div>
        </div>
      </main>
    </div>
  );
}

export function LoginPage() {
  const { login, loginWithPasskey, verifyMfa } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [organizationSlug, setOrganizationSlug] = useState("");
  const [challenge, setChallenge] = useState<MfaChallenge | null>(null);
  const [mfaCode, setMfaCode] = useState("");
  const [useRecoveryCode, setUseRecoveryCode] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const from = (location.state as { from?: string } | null)?.from ?? "/";

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setPending(true);
    try {
      const result = await login({
        email,
        password,
        organization_slug: organizationSlug || undefined,
      });
      if (result) {
        setChallenge(result);
        return;
      }
      navigate(from, { replace: true });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Sign in failed.");
    } finally {
      setPending(false);
    }
  }

  async function onPasskeySignIn() {
    setError(null);
    if (!email) {
      setError("Enter your email address first.");
      return;
    }
    setPending(true);
    try {
      await loginWithPasskey(email, organizationSlug || undefined);
      navigate(from, { replace: true });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Passkey sign-in failed.");
    } finally {
      setPending(false);
    }
  }

  async function onMfaSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!challenge) return;
    setError(null);
    setPending(true);
    try {
      await verifyMfa(
        useRecoveryCode
          ? { mfa_token: challenge.mfa_token, recovery_code: mfaCode }
          : { mfa_token: challenge.mfa_token, code: mfaCode },
      );
      navigate(from, { replace: true });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Verification failed.");
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthFrame
      title="Sign in"
      description="Welcome back."
      footer={
        <>
          New to Humisense?{" "}
          <Link to="/register" className="font-medium text-foreground underline-offset-4 hover:underline">
            Create an organization
          </Link>
        </>
      }
    >
      {challenge ? (
        <form onSubmit={onMfaSubmit} className="space-y-4">
          <div className="border border-primary/25 bg-primary/5 p-3 text-xs leading-5 text-muted-foreground">
            <p className="flex items-center gap-2 font-medium text-foreground">
              <ShieldCheck className="size-4" aria-hidden="true" />
              Two-step verification required
            </p>
            <p className="mt-1">
              Enter the 6-digit code from your authenticator app for {challenge.user.email}.
            </p>
          </div>
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium">
              {useRecoveryCode ? "Recovery code" : "Authentication code"}
            </span>
            <span className="flex h-10 items-center gap-2 border bg-card px-3">
              <KeyRound className="size-3.5 text-muted-foreground" aria-hidden="true" />
              <input
                type="text"
                inputMode={useRecoveryCode ? "text" : "numeric"}
                autoComplete="one-time-code"
                required
                minLength={useRecoveryCode ? 4 : 6}
                maxLength={useRecoveryCode ? 64 : 6}
                value={mfaCode}
                onChange={(event) => setMfaCode(event.target.value)}
                className="h-full w-full bg-transparent font-mono text-sm tracking-[0.2em] outline-none"
                placeholder={useRecoveryCode ? "Recovery code" : "000000"}
              />
            </span>
          </label>
          {error ? (
            <p role="alert" className="border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
              {error}
            </p>
          ) : null}
          <Button type="submit" className="w-full" disabled={pending}>
            {pending ? "Verifying…" : "Verify and sign in"}
            {!pending ? <ArrowRight aria-hidden="true" /> : null}
          </Button>
          <button
            type="button"
            className="w-full text-center text-xs text-muted-foreground underline-offset-4 hover:underline"
            onClick={() => {
              setUseRecoveryCode((value) => !value);
              setMfaCode("");
              setError(null);
            }}
          >
            {useRecoveryCode ? "Use an authenticator code" : "Use a recovery code"}
          </button>
          <button
            type="button"
            className="w-full text-center text-xs text-muted-foreground underline-offset-4 hover:underline"
            onClick={() => {
              setChallenge(null);
              setMfaCode("");
              setError(null);
            }}
          >
            Use a different account
          </button>
        </form>
      ) : (
      <form onSubmit={onSubmit} className="space-y-4">
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">Email</span>
          <span className="flex h-10 items-center gap-2 border bg-card px-3">
            <Mail className="size-3.5 text-muted-foreground" aria-hidden="true" />
            <input
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className="h-full w-full bg-transparent text-sm outline-none"
              placeholder="you@company.com"
            />
          </span>
        </label>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">Password</span>
          <span className="flex h-10 items-center gap-2 border bg-card px-3">
            <LockKeyhole className="size-3.5 text-muted-foreground" aria-hidden="true" />
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="h-full w-full bg-transparent text-sm outline-none"
              placeholder="Your password"
            />
          </span>
        </label>
        <div className="flex justify-end">
          <Link
            to="/forgot-password"
            className="text-xs text-muted-foreground underline-offset-4 hover:underline"
          >
            Forgot password?
          </Link>
        </div>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">
            Organization slug <span className="font-normal text-muted-foreground">(optional)</span>
          </span>
          <input
            type="text"
            autoComplete="organization"
            value={organizationSlug}
            onChange={(event) => setOrganizationSlug(event.target.value)}
            className="h-10 w-full border bg-card px-3 text-sm outline-none"
            placeholder="north-river"
          />
        </label>
        {error ? (
          <p role="alert" className="border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
            {error}
          </p>
        ) : null}
        <Button type="submit" className="w-full" disabled={pending}>
          {pending ? "Signing in…" : "Sign in"}
          {!pending ? <ArrowRight aria-hidden="true" /> : null}
        </Button>
        {passkeysSupported() ? (
          <>
            <div className="flex items-center gap-3 text-[10px] uppercase tracking-[0.16em] text-muted-foreground">
              <span className="h-px flex-1 bg-border" />
              or
              <span className="h-px flex-1 bg-border" />
            </div>
            <Button
              type="button"
              variant="outline"
              className="w-full"
              disabled={pending || !email}
              onClick={onPasskeySignIn}
            >
              <Fingerprint aria-hidden="true" />
              Sign in with a passkey
            </Button>
          </>
        ) : null}
      </form>
      )}
    </AuthFrame>
  );
}
