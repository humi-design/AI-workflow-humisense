import { useQuery } from "@tanstack/react-query";
import {
  Bell,
  Building2,
  Check,
  Database,
  KeyRound,
  MonitorCog,
  Moon,
  PlugZap,
  Sun,
  UsersRound,
} from "lucide-react";
import { useState } from "react";

import { useShell } from "@/components/layout/shell-context";
import { DataTable, type DataTableColumn } from "@/components/shell/data-table";
import { PageHeader } from "@/components/shell/page-header";
import { Panel, SectionHeading, StatusLabel } from "@/components/shell/presentation";
import { SourceBadge } from "@/components/shell/source-badge";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import { SystemStatusCard } from "@/components/system-status-card";
import { fetchConnectors } from "@/lib/api/connectors";
import { fetchHealthSummary, fetchServiceMeta, systemKeys } from "@/lib/api/health";
import { getAccessToken } from "@/lib/api/session";
import { demoUser } from "@/lib/demo-data";
import { formatRelative } from "@/lib/format";
import { useTheme } from "@/providers/theme-provider";
import { cn } from "@/lib/utils";

type SettingsTab = "organization" | "members" | "connections" | "notifications" | "appearance" | "platform";

const TABS: Array<{ id: SettingsTab; label: string; icon: typeof Building2 }> = [
  { id: "organization", label: "Organization", icon: Building2 },
  { id: "members", label: "Members & access", icon: UsersRound },
  { id: "connections", label: "Connections", icon: PlugZap },
  { id: "notifications", label: "Notifications", icon: Bell },
  { id: "appearance", label: "Appearance", icon: MonitorCog },
  { id: "platform", label: "Platform", icon: Database },
];

interface Member {
  id: string;
  name: string;
  email: string;
  role: string;
  status: "active" | "invited" | "on_leave";
}

const MEMBERS: Member[] = [
  { id: "u_1", name: "Maya Chen", email: "maya.chen@northriver.example", role: "Operations lead", status: "active" },
  { id: "u_2", name: "R. Patel", email: "r.patel@northriver.example", role: "Quality lead", status: "active" },
  { id: "u_3", name: "J. Ortiz", email: "j.ortiz@northriver.example", role: "Line supervisor", status: "active" },
  { id: "u_4", name: "S. Novak", email: "s.novak@northriver.example", role: "Maintenance planner", status: "on_leave" },
  { id: "u_5", name: "A. Silva", email: "a.silva@northriver.example", role: "Customer care", status: "invited" },
];

const CONNECTIONS = [
  { id: "c_1", name: "Line 3 OPC-UA gateway", type: "OPC-UA", status: "active", lastSync: "18 sec ago", detail: "Torque, vibration and cycle signals" },
  { id: "c_2", name: "Plant MQTT broker", type: "MQTT", status: "active", lastSync: "4 sec ago", detail: "Asset telemetry and edge events" },
  { id: "c_3", name: "ERP work orders", type: "REST", status: "active", lastSync: "6 min ago", detail: "Maintenance and production orders" },
  { id: "c_4", name: "Quality mailbox", type: "Email", status: "active", lastSync: "12 min ago", detail: "Supplier documents and customer care" },
  { id: "c_5", name: "Compressor historian", type: "OPC-UA", status: "error", lastSync: "22 min ago", detail: "Waiting for spare sensor" },
];

const memberColumns: DataTableColumn<Member>[] = [
  {
    key: "member",
    header: "Member",
    render: (member) => (
      <div className="flex items-center gap-3">
        <span className="flex size-8 items-center justify-center border bg-muted/40 font-mono text-[9px]">
          {member.name.split(" ").map((part) => part[0]).slice(0, 2).join("")}
        </span>
        <div>
          <p className="text-sm font-medium">{member.name}</p>
          <p className="font-mono text-[9px] text-muted-foreground">{member.email}</p>
        </div>
      </div>
    ),
  },
  { key: "role", header: "Role", render: (member) => <span className="text-xs text-muted-foreground">{member.role}</span> },
  { key: "status", header: "Status", render: (member) => <StatusLabel status={member.status} /> },
  {
    key: "action",
    header: "",
    render: () => (
      <Button variant="ghost" size="sm" disabled title="Member management arrives with the authentication slice.">
        Manage
      </Button>
    ),
  },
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
  const { theme, toggleTheme } = useTheme();
  const [active, setActive] = useState<SettingsTab>("organization");
  const [saved, setSaved] = useState(false);
  const [notifications, setNotifications] = useState({
    approvals: true,
    critical: true,
    mentions: true,
    digest: false,
  });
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
  const connections = token ? (liveConnections ?? []) : CONNECTIONS;
  const connectionsSource = token
    ? connectorsQuery.isError
      ? "demo-fallback"
      : "live"
    : "demo";

  const save = () => {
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
              {organization.name} · {organization.plan}
            </span>
          </>
        }
        actions={
          saved ? (
            <span className="flex items-center gap-2 border border-success/25 bg-success/5 px-3 py-2 text-xs text-success">
              <Check className="size-3.5" aria-hidden="true" />
              Demo settings saved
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
                  <input defaultValue={organization.name} className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary" />
                </label>
                <label className="block">
                  <span className="eyebrow text-muted-foreground">Primary site</span>
                  <input defaultValue={organization.site} className="mt-2 h-10 w-full border bg-background px-3 text-sm outline-none focus:border-primary" />
                </label>
                <label className="block">
                  <span className="eyebrow text-muted-foreground">Plan</span>
                  <input defaultValue={organization.plan} readOnly className="mt-2 h-10 w-full border bg-muted/40 px-3 text-sm text-muted-foreground outline-none" />
                </label>
                <label className="block">
                  <span className="eyebrow text-muted-foreground">Organization ID</span>
                  <input defaultValue={organization.id} readOnly className="mt-2 h-10 w-full border bg-muted/40 px-3 font-mono text-[11px] text-muted-foreground outline-none" />
                </label>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t px-4 py-4 sm:px-5">
                <p className="text-[11px] leading-5 text-muted-foreground">
                  Organization identity is derived from your session. These fields are illustrative in the shell.
                </p>
                <Button onClick={save}>Save changes</Button>
              </div>
            </Panel>
          ) : null}

          {active === "members" ? (
            <Panel>
              <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4 sm:px-5">
                <SectionHeading title="Members & access" description="People inside the organization boundary." />
                <Button variant="outline" size="sm" disabled title="Invitations arrive with the authentication slice.">
                  <UsersRound aria-hidden="true" />
                  Invite member
                </Button>
              </div>
              <DataTable columns={memberColumns} rows={MEMBERS} getRowKey={(member) => member.id} />
              <div className="flex items-center gap-2 border-t px-4 py-3 text-[11px] text-muted-foreground">
                <KeyRound className="size-3.5" aria-hidden="true" />
                Role and permission management is represented in the data layer; the access slice will wire it to routes.
              </div>
            </Panel>
          ) : null}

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

          {active === "notifications" ? (
            <Panel>
              <div className="border-b px-4 py-4 sm:px-5">
                <SectionHeading title="Notifications" description="What reaches you, and when." />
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
                <Button onClick={save}>Save preferences</Button>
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
                  <SourceBadge source="demo" />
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
                    <dd className="mt-1 text-xs">{demoUser.email}</dd>
                  </div>
                  <div>
                    <dt className="eyebrow text-muted-foreground">Tenant</dt>
                    <dd className="mt-1 text-xs">{organization.name}</dd>
                  </div>
                </dl>
                <p className="border-t px-4 py-3 text-[11px] leading-5 text-muted-foreground sm:px-5">
                  Domain screens use live API data when a session token is present. Without one, they
                  use explicitly labelled demo fixtures. Health and meta are always read from the API.
                </p>
              </Panel>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
