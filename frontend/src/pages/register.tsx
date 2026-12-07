import { ArrowRight, Building2, LockKeyhole, Mail, UserRound } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import type { AuthBundle } from "@/lib/api/auth";
import { AuthFrame } from "@/pages/login";
import { useAuth } from "@/providers/auth-provider";

function slugify(value: string): string {
  return value
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80);
}

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [organizationName, setOrganizationName] = useState("");
  const [organizationSlug, setOrganizationSlug] = useState("");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [registered, setRegistered] = useState<AuthBundle | null>(null);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setPending(true);
    try {
      const bundle = await register({
        organization_name: organizationName,
        organization_slug: organizationSlug || slugify(organizationName),
        full_name: fullName || undefined,
        email,
        password,
      });
      setRegistered(bundle);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Registration failed.");
    } finally {
      setPending(false);
    }
  }

  if (registered) {
    return (
      <AuthFrame
        title="Workspace created"
        description="Verify your email."
        footer={
          <Link to="/login" className="font-medium text-foreground underline-offset-4 hover:underline">
            Sign in instead
          </Link>
        }
      >
        <div className="space-y-4">
          <div className="border bg-card p-4 text-sm leading-6 text-muted-foreground">
            <p className="font-medium text-foreground">{registered.organization.name}</p>
            <p className="mt-1">
              {registered.email_status === "failed"
                ? "The account exists, but the verification email could not be queued. Request a new link from account settings."
                : "A verification email is queued for delivery. Delivery is retried automatically if the provider is temporarily unavailable."}
            </p>
            {registered.email_outbox_id ? (
              <p className="mt-2 font-mono text-[10px] uppercase tracking-[0.1em]">
                delivery {registered.email_status ?? "queued"}
              </p>
            ) : null}
          </div>
          <Button className="w-full" onClick={() => navigate("/", { replace: true })}>
            Continue to workspace
            <ArrowRight aria-hidden="true" />
          </Button>
        </div>
      </AuthFrame>
    );
  }

  return (
    <AuthFrame
      title="New organization"
      description="Create your workspace."
      footer={
        <>
          Already have an account?{" "}
          <Link to="/login" className="font-medium text-foreground underline-offset-4 hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={onSubmit} className="space-y-4">
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">Organization name</span>
          <span className="flex h-10 items-center gap-2 border bg-card px-3">
            <Building2 className="size-3.5 text-muted-foreground" aria-hidden="true" />
            <input
              type="text"
              required
              value={organizationName}
              onChange={(event) => {
                setOrganizationName(event.target.value);
                if (!organizationSlug) setOrganizationSlug(slugify(event.target.value));
              }}
              className="h-full w-full bg-transparent text-sm outline-none"
              placeholder="North River Works"
            />
          </span>
        </label>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">Organization slug</span>
          <input
            type="text"
            required
            value={organizationSlug}
            onChange={(event) => setOrganizationSlug(slugify(event.target.value))}
            className="h-10 w-full border bg-card px-3 font-mono text-xs outline-none"
            placeholder="north-river"
            pattern="[a-z0-9][a-z0-9_-]*"
          />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">Your name</span>
          <span className="flex h-10 items-center gap-2 border bg-card px-3">
            <UserRound className="size-3.5 text-muted-foreground" aria-hidden="true" />
            <input
              type="text"
              autoComplete="name"
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              className="h-full w-full bg-transparent text-sm outline-none"
              placeholder="Maya Chen"
            />
          </span>
        </label>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">Work email</span>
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
              autoComplete="new-password"
              required
              minLength={10}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="h-full w-full bg-transparent text-sm outline-none"
              placeholder="At least 10 characters"
            />
          </span>
        </label>
        {error ? (
          <p role="alert" className="border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
            {error}
          </p>
        ) : null}
        <Button type="submit" className="w-full" disabled={pending}>
          {pending ? "Creating workspace…" : "Create workspace"}
          {!pending ? <ArrowRight aria-hidden="true" /> : null}
        </Button>
      </form>
    </AuthFrame>
  );
}
