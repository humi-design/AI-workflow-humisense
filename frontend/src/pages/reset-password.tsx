import { ArrowRight, KeyRound, LockKeyhole } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { confirmPasswordReset } from "@/lib/api/auth";
import { AuthFrame } from "@/pages/login";

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const [token, setToken] = useState(params.get("token") ?? "");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    if (password !== confirmation) {
      setError("The passwords do not match.");
      return;
    }
    setPending(true);
    try {
      await confirmPasswordReset(token, password);
      setMessage("Password updated. You can sign in with the new password.");
      setPassword("");
      setConfirmation("");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Password reset failed.");
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthFrame
      title="Reset password"
      description="Choose a new password."
      footer={
        <Link to="/login" className="font-medium text-foreground underline-offset-4 hover:underline">
          Back to sign in
        </Link>
      }
    >
      <form onSubmit={onSubmit} className="space-y-4">
        <div className="flex size-10 items-center justify-center border bg-card">
          <KeyRound className="size-5 text-muted-foreground" aria-hidden="true" />
        </div>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">Reset token</span>
          <input
            required
            value={token}
            onChange={(event) => setToken(event.target.value)}
            className="h-10 w-full border bg-card px-3 font-mono text-xs outline-none"
            placeholder="Paste your token"
          />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">New password</span>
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
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">Confirm new password</span>
          <span className="flex h-10 items-center gap-2 border bg-card px-3">
            <LockKeyhole className="size-3.5 text-muted-foreground" aria-hidden="true" />
            <input
              type="password"
              autoComplete="new-password"
              required
              minLength={10}
              value={confirmation}
              onChange={(event) => setConfirmation(event.target.value)}
              className="h-full w-full bg-transparent text-sm outline-none"
              placeholder="Repeat the password"
            />
          </span>
        </label>
        {message ? (
          <p className="border border-success/30 bg-success/5 px-3 py-2 text-xs text-success">
            {message}
          </p>
        ) : null}
        {error ? (
          <p role="alert" className="border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
            {error}
          </p>
        ) : null}
        <Button type="submit" className="w-full" disabled={pending}>
          {pending ? "Updating…" : "Update password"}
          {!pending ? <ArrowRight aria-hidden="true" /> : null}
        </Button>
      </form>
    </AuthFrame>
  );
}
