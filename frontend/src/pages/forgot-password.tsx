import { ArrowRight, Mail } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { requestPasswordReset } from "@/lib/api/auth";
import { AuthFrame } from "@/pages/login";

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    setPending(true);
    try {
      await requestPasswordReset(email);
      setMessage("If the account exists, a reset message has been queued.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Request failed.");
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthFrame
      title="Password reset"
      description="Recover access."
      footer={
        <Link to="/login" className="font-medium text-foreground underline-offset-4 hover:underline">
          Back to sign in
        </Link>
      }
    >
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm leading-6 text-muted-foreground">
          Enter the email on your account. For security, the response is the same whether or not
          the address exists.
        </p>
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
          {pending ? "Requesting…" : "Send reset link"}
          {!pending ? <ArrowRight aria-hidden="true" /> : null}
        </Button>
      </form>
    </AuthFrame>
  );
}
