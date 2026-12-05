import {
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  CircleAlert,
  Clock3,
  Factory,
  Inbox,
  Sparkles,
} from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

import { useShell } from "@/components/layout/shell-context";
import { DataTable, type DataTableColumn } from "@/components/shell/data-table";
import { PageHeader } from "@/components/shell/page-header";
import {
  MetricStrip,
  Panel,
  PriorityLabel,
  ProgressBar,
  RiskLabel,
  SectionHeading,
  StatusLabel,
} from "@/components/shell/presentation";
import { SourceBadge, SourceNote } from "@/components/shell/source-badge";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import {
  demoActivities,
  demoAgents,
  demoAlerts,
  demoTasks,
  type WorkItem,
} from "@/lib/demo-data";
import type { DataSource } from "@/lib/hooks/use-workspace-data";
import { useApprovals, useProduction, useWorkItems } from "@/lib/hooks/use-workspace-data";
import { cn } from "@/lib/utils";
import { useAuth } from "@/providers/auth-provider";

function combineSources(sources: DataSource[]): DataSource {
  if (sources.includes("demo-fallback")) return "demo-fallback";
  if (sources.every((source) => source === "live")) return "live";
  return "demo";
}

const workColumns: DataTableColumn<WorkItem>[] = [
  {
    key: "work",
    header: "Work",
    className: "min-w-[18rem]",
    render: (item) => (
      <div className="flex items-start gap-3">
        <span className="mt-0.5 font-mono text-[9px] text-muted-foreground">{item.code}</span>
        <div className="min-w-0">
          <p className="truncate text-sm font-medium">{item.title}</p>
          <p className="mt-0.5 truncate font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
            {item.sourceLabel} · {item.category}
          </p>
        </div>
      </div>
    ),
  },
  {
    key: "owner",
    header: "Owner",
    render: (item) => (
      <span className="flex items-center gap-2 whitespace-nowrap text-xs">
        <span className="flex size-6 items-center justify-center border bg-muted/40 font-mono text-[9px]">
          {item.ownerInitials}
        </span>
        {item.owner}
      </span>
    ),
  },
  {
    key: "priority",
    header: "Priority",
    render: (item) => <PriorityLabel priority={item.priority} />,
  },
  {
    key: "status",
    header: "Status",
    render: (item) => <StatusLabel status={item.status} />,
  },
  {
    key: "due",
    header: "Due",
    render: (item) => <span className="whitespace-nowrap font-mono text-[10px] text-muted-foreground">{item.dueLabel}</span>,
  },
];

export function HomePage() {
  const { session } = useAuth();
  const firstName = session?.user.full_name?.trim().split(/\s+/)[0] ?? "there";
  const navigate = useNavigate();
  const { openCompanion } = useShell();
  const workItems = useWorkItems();
  const approvals = useApprovals();
  const production = useProduction();
  const source = combineSources([workItems.source, approvals.source, production.source]);
  const openWork = workItems.data.filter((item) => !["completed", "cancelled", "rejected"].includes(item.status));
  const todayWork = openWork.slice(0, 5);
  const alerts = production.data.anomalies.length > 0 ? production.data.anomalies : demoAlerts;
  const lines = production.data.lines;
  const runningMachines = lines.flatMap((line) => line.machines).filter((machine) => machine.status === "running").length;
  const totalMachines = lines.flatMap((line) => line.machines).length;
  const today = new Intl.DateTimeFormat(undefined, {
    weekday: "long",
    month: "long",
    day: "numeric",
  }).format(new Date());

  return (
    <div className="space-y-7">
      <PageHeader
        eyebrow="Operations / Home"
        title={`Good morning, ${firstName}.`}
        description="The plant is running. Two decisions need you before the afternoon shift, and the Line 3 quality signal is still the highest-risk item in the queue."
        meta={
          <>
            <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Clock3 className="size-3.5" aria-hidden="true" />
              {today} · Shift A
            </span>
            <SourceBadge source={source} />
            <SourceNote source={source} />
          </>
        }
        actions={
          <>
            <Button asChild variant="outline">
              <Link to="/inbox">
                <Inbox aria-hidden="true" />
                Open inbox
              </Link>
            </Button>
            <Button onClick={() => openCompanion("Home dashboard")}>
              <Sparkles aria-hidden="true" />
              Ask Companion
            </Button>
          </>
        }
      />

      <MetricStrip
        metrics={[
          {
            label: "Open work",
            value: String(openWork.length),
            detail: `${workItems.data.filter((item) => item.priority === "urgent").length} urgent · ${todayWork.length} due today`,
            tone: "warning",
          },
          {
            label: "Pending work",
            value: String(workItems.data.filter((item) => item.status === "new" || item.status === "triaged").length),
            detail: "Waiting for triage or ownership",
            tone: "info",
          },
          {
            label: "AI work in progress",
            value: String(demoTasks.filter((task) => task.status === "ai_working" || task.status === "in_progress").length),
            detail: `${demoAgents.filter((agent) => agent.status === "running").length} agent active`,
            tone: "ai",
          },
          {
            label: "Awaiting approval",
            value: String(approvals.data.filter((approval) => approval.status === "pending").length),
            detail: `${approvals.data.filter((approval) => approval.risk === "high").length} high-risk decision`,
            tone: "critical",
          },
        ]}
      />

      <div className="grid items-start gap-6 xl:grid-cols-[1.6fr_1fr]">
        <Panel>
          <div className="border-b px-4 py-4 sm:px-5">
            <SectionHeading
              title="Today's work"
              description="The queue ordered by operational urgency, not arrival time."
              action={
                <Button asChild variant="ghost" size="sm">
                  <Link to="/inbox">
                    View all
                    <ArrowRight aria-hidden="true" />
                  </Link>
                </Button>
              }
            />
          </div>
          <DataTable
            columns={workColumns}
            rows={todayWork}
            getRowKey={(item) => item.id}
            onRowClick={(item) => navigate(`/inbox?work=${item.id}`)}
            isLoading={workItems.isLoading}
            error={workItems.error}
            onRetry={workItems.refetch}
            emptyTitle="The queue is clear"
            emptyDescription="No open work is waiting for a decision right now."
            loadingRows={4}
          />
        </Panel>

        <div className="space-y-6">
          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading
                title="Important alerts"
                description="Signals that crossed a control limit."
                action={<StatusIndicator tone={alerts.length > 0 ? "critical" : "ok"} label={`${alerts.length} open`} />}
              />
            </div>
            <div className="divide-y">
              {alerts.slice(0, 3).map((alert) => (
                <div key={alert.id} className="flex gap-3 px-4 py-4">
                  <span
                    className={cn(
                      "mt-0.5 flex size-7 shrink-0 items-center justify-center border",
                      alert.severity === "critical"
                        ? "border-destructive/25 bg-destructive/10 text-destructive"
                        : alert.severity === "warning"
                          ? "border-warning/25 bg-warning/10 text-warning-foreground dark:text-warning"
                          : "border-border bg-muted/40 text-muted-foreground",
                    )}
                  >
                    <CircleAlert className="size-3.5" aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <p className="text-sm font-medium leading-5">{alert.title}</p>
                    <p className="mt-1 text-xs leading-5 text-muted-foreground">{alert.detail}</p>
                    <p className="mt-2 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                      {alert.source} · {alert.time}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </Panel>

          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading
                title="Awaiting approval"
                description="Human decisions with operational consequences."
                action={
                  <Button asChild variant="ghost" size="sm">
                    <Link to="/inbox">
                      Review
                      <ArrowRight aria-hidden="true" />
                    </Link>
                  </Button>
                }
              />
            </div>
            <div className="divide-y">
              {approvals.data.slice(0, 2).map((approval) => (
                <div key={approval.id} className="px-4 py-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-mono text-[9px] text-muted-foreground">{approval.code} · {approval.taskCode}</p>
                      <p className="mt-1 text-sm font-medium leading-5">{approval.title}</p>
                    </div>
                    <RiskLabel risk={approval.risk} />
                  </div>
                  <p className="mt-2 line-clamp-2 text-xs leading-5 text-muted-foreground">{approval.summary}</p>
                  <div className="mt-3 flex items-center justify-between gap-2">
                    <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">
                      {approval.requestedBy} · {approval.age}
                    </span>
                    <Button asChild variant="outline" size="sm">
                      <Link to={`/inbox?approval=${approval.id}`}>
                        Review
                        <ArrowUpRight aria-hidden="true" />
                      </Link>
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      </div>

      <Panel>
        <div className="flex flex-col gap-4 border-b px-4 py-4 sm:flex-row sm:items-end sm:justify-between sm:px-5">
          <SectionHeading
            title="Production overview"
            description="OEE, output and asset health across the active lines."
          />
          <div className="flex items-center gap-4 text-xs text-muted-foreground">
            <span className="flex items-center gap-1.5">
              <Factory className="size-3.5" aria-hidden="true" />
              {lines.length} lines
            </span>
            <span className="flex items-center gap-1.5">
              <CheckCircle2 className="size-3.5 text-success" aria-hidden="true" />
              {runningMachines}/{totalMachines} machines running
            </span>
            <Button asChild variant="ghost" size="sm">
              <Link to="/production">
                Open production
                <ArrowRight aria-hidden="true" />
              </Link>
            </Button>
          </div>
        </div>
        <div className="divide-y">
          {lines.map((line) => (
            <div key={line.id} className="grid gap-3 px-4 py-4 sm:grid-cols-[1.1fr_1fr_1.2fr_auto] sm:items-center sm:px-5">
              <div>
                <p className="text-sm font-medium">{line.name}</p>
                <p className="mt-0.5 text-xs text-muted-foreground">{line.product}</p>
              </div>
              <StatusLabel status={line.status} />
              <div className="flex items-center gap-3">
                <ProgressBar value={line.oee} tone={line.oee >= 85 ? "success" : "warning"} label={`${line.name} OEE`} />
                <span className="w-10 text-right font-mono text-[10px] text-muted-foreground">{line.oee}%</span>
              </div>
              <div className="flex items-center justify-between gap-3 sm:justify-end">
                <span className="font-mono text-[10px] text-muted-foreground">
                  {line.output.toLocaleString()} / {line.target.toLocaleString()}
                </span>
                <Link to="/production" className="text-muted-foreground transition-colors hover:text-primary" aria-label={`Open ${line.name}`}>
                  <ArrowUpRight className="size-4" aria-hidden="true" />
                </Link>
              </div>
            </div>
          ))}
        </div>
      </Panel>

      <div className="grid gap-6 xl:grid-cols-2">
        <Panel>
          <div className="border-b px-4 py-4 sm:px-5">
            <SectionHeading
              title="AI work in progress"
              description="Tasks currently delegated to an agent or running with AI assistance."
              action={<StatusIndicator tone="ai" label={`${demoAgents.filter((agent) => agent.status === "running").length} active`} />}
            />
          </div>
          <div className="divide-y">
            {demoTasks.map((task) => (
              <div key={task.id} className="grid gap-3 px-4 py-4 sm:grid-cols-[1fr_auto] sm:items-center sm:px-5">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[9px] text-muted-foreground">{task.code}</span>
                    <StatusLabel status={task.status} />
                  </div>
                  <p className="mt-1 truncate text-sm font-medium">{task.title}</p>
                  <p className="mt-1 text-xs text-muted-foreground">{task.owner}</p>
                </div>
                <div className="flex items-center gap-3 sm:w-40">
                  <ProgressBar value={task.progress} tone={task.progress > 60 ? "success" : "primary"} label={`${task.code} progress`} />
                  <span className="w-8 text-right font-mono text-[10px] text-muted-foreground">{task.progress}%</span>
                </div>
              </div>
            ))}
          </div>
        </Panel>

        <Panel>
          <div className="border-b px-4 py-4 sm:px-5">
            <SectionHeading title="Recent activity" description="Human decisions, agent actions and system events." />
          </div>
          <ol className="divide-y">
            {demoActivities.map((activity) => (
              <li key={activity.id} className="flex gap-3 px-4 py-4 sm:px-5">
                <span
                  className={cn(
                    "mt-1.5 size-1.5 shrink-0 rounded-full",
                    activity.kind === "ai" ? "bg-primary" : activity.kind === "system" ? "bg-chart-3" : "bg-success",
                  )}
                  aria-hidden="true"
                />
                <div className="min-w-0 flex-1">
                  <p className="text-sm leading-5">
                    <span className="font-medium">{activity.actor}</span>{" "}
                    <span className="text-muted-foreground">{activity.action}</span>{" "}
                    <span className="font-mono text-[10px] text-foreground">{activity.target}</span>
                  </p>
                  <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">{activity.time}</p>
                </div>
              </li>
            ))}
          </ol>
        </Panel>
      </div>
    </div>
  );
}
