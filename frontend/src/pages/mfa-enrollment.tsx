import { LogOut, ShieldCheck } from "lucide-react";

import { SecurityPanel } from "@/components/settings/security-panel";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/providers/auth-provider";

export function MfaEnrollmentPage() {
  const { session, logout } = useAuth();

  return (
    <div className="min-h-screen bg-background px-4 py-10 sm:px-8">
      <div className="mx-auto max-w-3xl space-y-6">
        <header className="flex flex-wrap items-start justify-between gap-4 border-b pb-5">
          <div>
            <p className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.16em] text-muted-foreground">
              <ShieldCheck className="size-4" aria-hidden="true" />
              Organization security policy
            </p>
            <h1 className="mt-2 font-display text-2xl font-semibold tracking-[-0.03em]">
              Two-step verification is required
            </h1>
            <p className="mt-2 max-w-xl text-sm leading-6 text-muted-foreground">
              {session?.organization.name ?? "Your organization"} requires MFA before you can use
              the workspace. Enroll an authenticator now. This page is the only application area
              available until enrollment is complete.
            </p>
          </div>
          <Button variant="outline" size="sm" onClick={() => void logout()}>
            <LogOut aria-hidden="true" />
            Sign out
          </Button>
        </header>
        <SecurityPanel />
      </div>
    </div>
  );
}
