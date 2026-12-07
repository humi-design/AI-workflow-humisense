import { ArrowRight, MailCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { confirmEmailVerification } from "@/lib/api/auth";
import { AuthFrame } from "@/pages/login";

export function VerifyEmailPage() {
  const [params] = useSearchParams();
  const [token, setToken] = useState(params.get("token") ?? "");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    setPending(true);
    try {
      await confirmEmailVerification(token);
      setMessage("Your email address is verified. You can sign in now.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Verification failed.");
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthFrame
      title="Email verification"
      description="Confirm your address."
      footer={
        <Link to="/login" className="font-medium text-foreground underline-offset-4 hover:underline">
          Back to sign in
        </Link>
      }
    >
      <form onSubmit={onSubmit} className="space-y-4">
        <div className="flex size-10 items-center justify-center border bg-card">
          <MailCheck className="size-5 text-muted-foreground" aria-hidden="true" />
        </div>
        <p className="text-sm leading-6 text-muted-foreground">
          Verification links expire and can be used once. Paste the token from your email if it was
          not opened directly.
        </p>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium">Verification token</span>
          <input
            required
            value={token}
            onChange={(event) => setToken(event.target.value)}
            className="h-10 w-full border bg-card px-3 font-mono text-xs outline-none"
            placeholder="Paste your token"
          />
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
        <Button type="submit" className="w-full" disabled={pending || !token}>
          {pending ? "Verifying…" : "Verify email"}
          {!pending ? <ArrowRight aria-hidden="true" /> : null}
        </Button>
      </form>
    </AuthFrame>
  );
}
