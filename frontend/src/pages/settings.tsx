import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Bell,
  Building2,
  Check,
  Database,
  Mail,
  MonitorCog,
  Moon,
  PlugZap,
  ShieldCheck,
  Sparkles,
  Sun,
  UsersRound,
} from "lucide-react";
import { useEffect, useState } from "react";

import { useShell } from "@/components/layout/shell-context";
import { AiPanel } from "@/components/settings/ai-panel";
import { EmailPanel } from "@/components/settings/email-panel";
import { MembersPanel } from "@/components/settings/members-panel";
import { PlatformPanel } from "@/components/settings/platform-panel";
import { SecurityPanel } from "@/components/settings/security-panel";
import { PageHeader } from "@/components/shell/page-header";
import { Panel, SectionHeading, StatusLabel } from "@/components/shell/presentation";
import { SourceBadge } from "@/components/shell/source-badge";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import { SystemStatusCard } from "@/components/system-status-card";
import { updateCurrentOrganization } from "@/lib/api/auth";
import { fetchConnectors } from "@/lib/api/connectors";
import { fetchHealthSummary, fetchServiceMeta, systemKeys } from "@/lib/api/health";
import { getAccessToken } from "@/lib/api/session";
import { formatRelative } from "@/lib/format";
import { useAuth } from "@/providers/auth-provider";
import { useTheme } from "@/providers/theme-provider";
import { cn } from "@/lib/utils";

type SettingsTab =
  | "organization"
  | "members"
  | "security"
  | "email"
  | "connections"
  | "ai"
  | "notifications"
  | "appearance"
  | "platform";

const TABS: Array<{ id: SettingsTab; label: string; icon: typeof Building2 }> = [
  { id: "organization", label: "Organization", icon: Building2 },
  { id: "members", label: "Members & access", icon: UsersRound },
  { id: "security", label: "Security", icon: ShieldCheck },
  { id: "email", label: "Email & branding", icon: Mail },
  { id: "connections", label: "Connections", icon: PlugZap },
  { id: "ai", label: "AI providers", icon: Sparkles },
  { id: "notifications", label: "Notifications", icon: Bell },
  { id: "appearance", label: "Appearance", icon: MonitorCog },
  { id: "platform", label: "Platform", icon: Database },
];



function Toggle({
  checked,
  onChange,
  label,
  description,
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: string;
  description: string;
}) {
  return (
    <div className="flex items-start justify-between gap-4 border-b py-4 last:border-0">
      <div>
        <p className="text-sm font-medium">{label}</p>
        <p className="mt-1 text-xs leading-5 text-muted-foreground">{description}</p>
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={() => onChange(!checked)}
        className={cn("relative mt-0.5 h-5 w-9 shrink-0 border transition-colors", checked ? "border-primary bg-primary" : "border-border bg-muted")}
      >
        <span
          className={cn(
            "absolute top-0.5 size-3.5 bg-background transition-transform",
            checked ? "left-[1.15rem]" : "left-0.5",
          )}
          aria-hidden="true"
        />
      </button>
    </div>
  );
}

export function SettingsPage() {
  const { organization } = useShell();
  const { session, me } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const [active, setActive] = useState<SettingsTab>("organization");
  const [saved, setSaved] = useState(false);
  const [orgName, setOrgName] = useState(session?.organization.name ?? "");
  const [notifications, setNotifications] = useState<{
    approvals: boolean;
    critical: boolean;
    mentions: boolean;
    digest: boolean;
  }>(() => {
    const fallback = { approvals: true, critical: true, mentions: true, digest: false };
    try {
      return { ...fallback, ...JSON.parse(localStorage.getItem("humisense.notifications") ?? "{}") };
    } catch {
      return fallback;
    }
  });
  useEffect(() => {
    setOrgName(session?.organization.name ?? "");
  }, [session?.organization.name]);
  const healthQuery = useQuery({
    queryKey: systemKeys.health,
    queryFn: fetchHealthSummary,
    refetchInterval: 30_000,
  });
  const metaQuery = useQuery({
    queryKey: systemKeys.meta,
    queryFn: fetchServiceMeta,
    staleTime: 5 * 60_000,
  });
  const token = getAccessToken();
  const connectorsQuery = useQuery({
    queryKey: ["connectors", token],
    queryFn: fetchConnectors,
    enabled: Boolean(token),
    retry: false,
  });
  const liveConnections = connectorsQuery.data?.map((connector) => ({
    id: connector.id,
    name: connector.name,
    type: connector.connector_type.replaceAll("_", " "),
    status: connector.status,
    lastSync: connector.last_synced_at
      ? formatRelative(connector.last_synced_at)
      : "Not synced",
    detail:
      connector.description ??
      (connector.has_credentials
        ? "Credentials stored encrypted at rest."
        : "No credentials configured."),
  }));
  const connections = liveConnections ?? [];
  const connectionsSource = connectorsQuery.isError ? "offline" : "live";
  const updateOrganization = useMutation({
    mutationFn: () => updateCurrentOrganization({ name: orgName.trim() }),
    onSuccess: async () => {
      await me();
      setSaved(true);
      window.setTimeout(() => setSaved(false), 2500);
    },
  });
  const saveNotifications = () => {
    localStorage.setItem("humisense.notifications", JSON.stringify(notifications));
    setSaved(true);
    window.setTimeout(() => setSaved(false), 2500);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="System / Settings"
        title="Workspace settings"
        description="Organization context, access, connected systems and the platform underneath the shell."
        meta={
          <>
            <StatusIndicator tone="ok" label="Tenant scoped" />
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              {organization.name} · {organization.slug}
            </span>
          </>
        }
        actions={
          saved ? (
            <span className="flex items-center gap-2 border border-success/25 bg-success/5 px-3 py-2 text-xs text-success">
              <Check className="size-3.5" aria-hidden="true" />
              Settings saved
            </span>
          ) : null
        }
      />

      <div className="grid gap-6 lg:grid-cols-[15rem_1fr]">
        <nav className="h-fit border bg-card p-1.5" aria-label="Settings sections">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActive(tab.id)}
              className={cn(
                "flex w-full items-center gap-2.5 px-3 py-2.5 text-left text-sm transition-colors",
                active === tab.id
                  ? "bg-foreground text-background"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            >
              <tab.icon className="size-4" aria-hidden="true" />
              {tab.label}
            </button>
          ))}
        </nav>

        <div className="min-w-0 space-y-6">
          {active === "organization" ? (
            <Panel>
              <div className="border-b px-4 py-4 sm:px-5">
                <SectionHeading title="Organization" description="The tenant boundary for every record and agent run." />
              </div>
              <div className="grid gap-5 px-4 py-5 sm:grid-cols-2 sm:px-5">
                <label className="block">
                  <span className="eyebrow text-muted-foreground">Display name</span>
                  <input value={orgName} onChange={(event) => setOrgName(event.target.value)} maxLength={160} className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary" />
                </label>
                <label className="block">
                  <span className="eyebrow text-muted-foreground">Slug</span>
                  <input value={organization.slug} readOnly className="mt-2 h-10 w-full border bg-muted/40 px-3 font-mono text-[11px] text-muted-foreground outline-none" />
                </label>
                <label className="block">
                  <span className="eyebrow text-muted-foreground">Status</span>
                  <input value={session?.organization.status ?? ""} readOnly className="mt-2 h-10 w-full border bg-muted/40 px-3 text-sm capitalize text-muted-foreground outline-none" />
                </label>
                <label className="block">
                  <span className="eyebrow text-muted-foreground">Organization ID</span>
                  <input value={organization.id} readOnly className="mt-2 h-10 w-full border bg-muted/40 px-3 font-mono text-[11px] text-muted-foreground outline-none" />
                </label>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t px-4 py-4 sm:px-5">
                <p className="text-[11px] leading-5 text-muted-foreground">
                  {updateOrganization.isError
                    ? updateOrganization.error instanceof Error
                      ? updateOrganization.error.message
                      : "The organization could not be updated."
                    : "Name changes are saved to the tenant and recorded in the audit trail."}
                </p>
                <Button onClick={() => updateOrganization.mutate()} disabled={!orgName.trim() || updateOrganization.isPending}>
                  Save changes
                </Button>
              </div>
            </Panel>
          ) : null}

          {active === "members" ? <MembersPanel /> : null}

          {active === "security" ? <SecurityPanel /> : null}

          {active === "email" ? <EmailPanel /> : null}

          {active === "connections" ? (
            <Panel>
              <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4 sm:px-5">
                <SectionHeading title="Connections" description="Systems that feed the unified inbox and the plant model." />
                <SourceBadge source={connectionsSource} />
              </div>
              {connectorsQuery.isLoading ? (
                <p className="px-4 py-5 text-xs text-muted-foreground sm:px-5">Loading connectors…</p>
              ) : null}
              {token && !connectorsQuery.isLoading && connections.length === 0 ? (
                <p className="px-4 py-5 text-xs text-muted-foreground sm:px-5">
                  No connectors configured yet. Create a CSV or webhook connector through the API.
                </p>
              ) : null}
              <div className="divide-y">
                {connections.map((connection) => (
                  <div key={connection.id} className="flex flex-col gap-2 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
                    <div className="flex items-start gap-3">
                      <span className="mt-0.5 flex size-8 items-center justify-center border bg-muted/40">
                        <PlugZap className="size-3.5 text-muted-foreground" aria-hidden="true" />
                      </span>
                      <div>
                        <p className="text-sm font-medium">{connection.name}</p>
                        <p className="mt-0.5 text-xs text-muted-foreground">{connection.detail}</p>
                        <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                          {connection.type} · {connection.lastSync}
                        </p>
                      </div>
                    </div>
                    <StatusLabel status={connection.status} />
                  </div>
                ))}
              </div>
              <div className="border-t px-4 py-3 text-[11px] text-muted-foreground">
                Connector credentials are encrypted at rest on the backend and are never returned
                to the browser. CSV and signed webhook connectors are operational today; other
                source adapters are prepared interfaces.
              </div>
            </Panel>
          ) : null}

          {active === "ai" ? <AiPanel /> : null}

          {active === "notifications" ? (
            <Panel>
              <div className="border-b px-4 py-4 sm:px-5">
                <SectionHeading title="Notifications" description="What reaches you, and when. Preferences are stored in this browser." />
              </div>
              <div className="px-4 sm:px-5">
                <Toggle
                  checked={notifications.approvals}
                  onChange={(checked) => setNotifications((current) => ({ ...current, approvals: checked }))}
                  label="Approval requests"
                  description="A decision is waiting for you."
                />
                <Toggle
                  checked={notifications.critical}
                  onChange={(checked) => setNotifications((current) => ({ ...current, critical: checked }))}
                  label="Critical operational alerts"
                  description="Control-limit breaches and asset faults."
                />
                <Toggle
                  checked={notifications.mentions}
                  onChange={(checked) => setNotifications((current) => ({ ...current, mentions: checked }))}
                  label="Mentions and handovers"
                  description="When an agent or teammate adds you to a thread."
                />
                <Toggle
                  checked={notifications.digest}
                  onChange={(checked) => setNotifications((current) => ({ ...current, digest: checked }))}
                  label="Daily shift digest"
                  description="A short summary at the end of each shift."
                />
              </div>
              <div className="flex justify-end border-t px-4 py-4 sm:px-5">
                <Button onClick={saveNotifications}>Save preferences</Button>
              </div>
            </Panel>
          ) : null}

          {active === "appearance" ? (
            <Panel>
              <div className="border-b px-4 py-4 sm:px-5">
                <SectionHeading title="Appearance" description="A quiet interface for long shifts." />
              </div>
              <div className="grid gap-4 px-4 py-5 sm:grid-cols-2 sm:px-5">
                {[
                  { id: "light" as const, label: "Warm light", icon: Sun, description: "Bone canvas, graphite type, copper accent." },
                  { id: "dark" as const, label: "Control room", icon: Moon, description: "Low-light graphite with the same signal language." },
                ].map((option) => (
                  <button
                    key={option.id}
                    type="button"
                    onClick={() => {
                      if (theme !== option.id) toggleTheme();
                    }}
                    className={cn(
                      "border p-4 text-left transition-colors",
                      theme === option.id ? "border-primary bg-primary/5" : "hover:bg-muted/40",
                    )}
                  >
                    <div className="flex items-center justify-between">
                      <option.icon className="size-4" aria-hidden="true" />
                      {theme === option.id ? <StatusIndicator tone="ai" label="Active" /> : null}
                    </div>
                    <p className="mt-3 text-sm font-medium">{option.label}</p>
                    <p className="mt-1 text-xs leading-5 text-muted-foreground">{option.description}</p>
                  </button>
                ))}
              </div>
            </Panel>
          ) : null}

          {active === "platform" ? (
            <div className="space-y-6">
              <PlatformPanel />
              <SystemStatusCard
                health={healthQuery.data}
                meta={metaQuery.data}
                isLoading={healthQuery.isLoading}
                error={healthQuery.error?.message ?? null}
                onRefresh={() => {
                  void healthQuery.refetch();
                  void metaQuery.refetch();
                }}
                isRefreshing={healthQuery.isFetching}
              />
              <Panel>
                <div className="flex items-center justify-between gap-3 border-b px-4 py-4 sm:px-5">
                  <SectionHeading title="Data boundary" description="Where the shell gets its data." />
                  <SourceBadge source={session ? "live" : "offline"} />
                </div>
                <dl className="grid gap-4 px-4 py-5 sm:grid-cols-2 sm:px-5">
                  <div>
                    <dt className="eyebrow text-muted-foreground">API base</dt>
                    <dd className="mt-1 font-mono text-xs">/api/v1</dd>
                  </div>
                  <div>
                    <dt className="eyebrow text-muted-foreground">Frontend</dt>
                    <dd className="mt-1 text-xs">React · Vite · TypeScript</dd>
                  </div>
                  <div>
                    <dt className="eyebrow text-muted-foreground">Session user</dt>
                    <dd className="mt-1 text-xs">{session?.user.email ?? ""}</dd>
                  </div>
                  <div>
                    <dt className="eyebrow text-muted-foreground">Tenant</dt>
                    <dd className="mt-1 text-xs">{organization.name}</dd>
                  </div>
                </dl>
                <p className="border-t px-4 py-3 text-[11px] leading-5 text-muted-foreground sm:px-5">
                  Domain screens use live tenant-scoped API data. There are no demo fixtures. Health and
                  meta are always read from the API.
                </p>
              </Panel>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
