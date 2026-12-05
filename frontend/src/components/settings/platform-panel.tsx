import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, ShieldAlert } from "lucide-react";
import { useState } from "react";

import { Dialog } from "@/components/shell/dialog";
import { Panel, SectionHeading, StatusLabel } from "@/components/shell/presentation";
import { Button } from "@/components/ui/button";
import { stepUp } from "@/lib/api/auth";
import {
  fetchPlatformOrganizations,
  transitionPlatformOrganization,
  type PlatformAction,
  type PlatformOrganization,
} from "@/lib/api/platform";
import { useAuth } from "@/providers/auth-provider";

interface PendingAction {
  organization: PlatformOrganization;
  action: PlatformAction;
}

function actionsFor(organization: PlatformOrganization): PlatformAction[] {
  if (organization.status === "active") return ["suspend", "archive"];
  if (organization.status === "suspended") return ["activate", "archive"];
  return ["reactivate"];
}

export function PlatformPanel() {
  const { session } = useAuth();
  const queryClient = useQueryClient();
  const [pending, setPending] = useState<PendingAction | null>(null);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const organizationsQuery = useQuery({
    queryKey: ["platform-organizations"],
    queryFn: fetchPlatformOrganizations,
    enabled: Boolean(session?.user.is_superuser),
  });

  const transitionMutation = useMutation({
    mutationFn: async (input: PendingAction) => {
      await stepUp({ password, code: code || undefined });
      return transitionPlatformOrganization({
        organizationId: input.organization.id,
        action: input.action,
        reason: reason || undefined,
      });
    },
    onSuccess: async (organization) => {
      setPending(null);
      setPassword("");
      setCode("");
      setReason("");
      setNotice(`${organization.name} is now ${organization.status}.`);
      await queryClient.invalidateQueries({ queryKey: ["platform-organizations"] });
    },
    onError: (caught: Error) => setError(caught.message),
  });

  if (!session?.user.is_superuser) {
    return (
      <Panel>
        <div className="flex items-center gap-3 px-4 py-5 text-sm text-muted-foreground sm:px-5">
          <ShieldAlert className="size-4" aria-hidden="true" />
          Platform lifecycle controls are restricted to platform administrators.
        </div>
      </Panel>
    );
  }

  return (
    <Panel>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4 sm:px-5">
        <SectionHeading
          title="Platform organizations"
          description="Suspend, archive or reactivate a tenant. Destructive actions require step-up authentication."
        />
        <Building2 className="size-5 text-muted-foreground" aria-hidden="true" />
      </div>
      {notice ? (
        <p className="border-b border-success/30 bg-success/5 px-4 py-2 text-xs text-success sm:px-5">
          {notice}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="border-b border-destructive/30 bg-destructive/5 px-4 py-2 text-xs text-destructive sm:px-5">
          {error}
        </p>
      ) : null}
      <div className="divide-y">
        {(organizationsQuery.data ?? []).map((organization) => (
          <div
            key={organization.id}
            className="flex flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-5"
          >
            <div>
              <p className="text-sm font-medium">{organization.name}</p>
              <p className="mt-0.5 font-mono text-[10px] text-muted-foreground">
                {organization.slug} · {organization.id}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <StatusLabel status={organization.status} />
              {actionsFor(organization).map((action) => (
                <Button
                  key={action}
                  variant={action === "archive" ? "destructive" : "outline"}
                  size="sm"
                  onClick={() => {
                    setError(null);
                    setPassword("");
                    setCode("");
                    setReason("");
                    setPending({ organization, action });
                  }}
                >
                  {action}
                </Button>
              ))}
            </div>
          </div>
        ))}
      </div>
      <div className="border-t px-4 py-3 text-[11px] leading-5 text-muted-foreground sm:px-5">
        Suspending or archiving revokes all active sessions for the tenant immediately. The action
        is recorded in the platform audit log.
      </div>

      <Dialog
        open={pending !== null}
        onOpenChange={(open) => {
          if (!open) setPending(null);
        }}
        title={pending ? `${pending.action} organization` : "Organization action"}
        description={
          pending
            ? `${pending.organization.name} will move to a new lifecycle state.`
            : undefined
        }
        footer={
          <>
            <Button variant="ghost" onClick={() => setPending(null)}>
              Cancel
            </Button>
            <Button
              variant={pending?.action === "archive" ? "destructive" : "default"}
              onClick={() => pending && transitionMutation.mutate(pending)}
              disabled={!password || transitionMutation.isPending}
            >
              {transitionMutation.isPending ? "Applying…" : "Confirm action"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          {error ? (
            <p role="alert" className="border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
              {error}
            </p>
          ) : null}
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium">Reason</span>
            <input
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              className="h-10 w-full border bg-card px-3 text-sm outline-none"
              maxLength={500}
            />
          </label>
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium">Current password</span>
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="h-10 w-full border bg-card px-3 text-sm outline-none"
            />
          </label>
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium">
              Authenticator code <span className="font-normal text-muted-foreground">(if MFA is enabled)</span>
            </span>
            <input
              inputMode="numeric"
              maxLength={6}
              value={code}
              onChange={(event) => setCode(event.target.value.replace(/\D/g, ""))}
              className="h-10 w-full border bg-card px-3 font-mono text-sm outline-none"
              placeholder="000000"
            />
          </label>
        </div>
      </Dialog>
    </Panel>
  );
}
