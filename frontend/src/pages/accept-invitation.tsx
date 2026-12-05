import { ArrowRight, Building2, LockKeyhole, UserRound } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { acceptInvitation } from "@/lib/api/auth";
import { AuthFrame } from "@/pages/login";
import { useAuth } from "@/providers/auth-provider";

export function AcceptInvitationPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { refresh } = useAuth();
  const [token, setToken] = useState(params.get("token") ?? "");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setPending(true);
    try {
      await acceptInvitation({
        token,
        password: password || undefined,
        full_name: fullName || undefined,
      });
      await refresh().catch(() => undefined);
      navigate("/", { replace: true });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Invitation could not be accepted.");
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthFrame
      title="Organization invitation"
      description="Join your team."
      footer={
        <Link to="/login" className="font-medium text-foreground underline-offset-4 hover:underline">
          Back to sign in
        </Link>
      }
    >
      <form onSubmit={onSubmit} className="space-y-4">
        <div className="flex size-10 items-center justify-center border bg-card">
          <Building2 className="size-5 text-muted-foreground" aria-hidden="true" />
        </div>
        <p className="text-sm leading-6 text-muted-foreground">
          Accept the invitation with the email address it was sent to. Existing accounts confirm
          their password; new accounts choose one.
        </p>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">Invitation token</span>
          <input
            required
            value={token}
            onChange={(event) => setToken(event.target.value)}
            className="h-10 w-full border bg-card px-3 font-mono text-xs outline-none"
            placeholder="Paste your token"
          />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">Your name</span>
          <span className="flex h-10 items-center gap-2 border bg-card px-3">
            <UserRound className="size-3.5 text-muted-foreground" aria-hidden="true" />
            <input
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              className="h-full w-full bg-transparent text-sm outline-none"
              placeholder="Optional"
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
        {error ? (
          <p role="alert" className="border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
            {error}
          </p>
        ) : null}
        <Button type="submit" className="w-full" disabled={pending}>
          {pending ? "Accepting…" : "Accept invitation"}
          {!pending ? <ArrowRight aria-hidden="true" /> : null}
        </Button>
      </form>
    </AuthFrame>
  );
}
