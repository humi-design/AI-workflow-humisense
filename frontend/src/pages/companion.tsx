import { ArrowUpRight, CircleCheck, Clock3, MessageSquareText, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";

import { CompanionConversation } from "@/components/companion/companion-conversation";
import { PageHeader } from "@/components/shell/page-header";
import { KeyValue, Panel, SectionHeading } from "@/components/shell/presentation";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import { useApprovals, useProduction, useWorkItems } from "@/lib/hooks/use-workspace-data";
import { useAuth } from "@/providers/auth-provider";

export function CompanionPage() {
  const { session } = useAuth();
  const work = useWorkItems();
  const approvals = useApprovals();
  const production = useProduction();
  const pendingApprovals = approvals.data.filter((approval) => approval.status === "pending");
  const openWork = work.data.filter((item) => !["completed", "cancelled", "rejected"].includes(item.status));
  const tracking = [
    ...production.data.anomalies.slice(0, 3).map((alert) => ({
      label: alert.title,
      detail: `${alert.severity} · ${alert.time}`,
      tone: alert.severity === "critical" ? ("critical" as const) : ("warning" as const),
    })),
    ...pendingApprovals.slice(0, 2).map((approval) => ({
      label: approval.title,
      detail: `Approval · ${approval.age}`,
      tone: "warning" as const,
    })),
  ].slice(0, 5);
  const nextMoves = [
    ...pendingApprovals.slice(0, 2).map(
      (approval) => `Decide ${approval.code}: ${approval.title}.`,
    ),
    ...openWork
      .filter((item) => item.priority === "urgent")
      .slice(0, 2)
      .map((item) => `Review ${item.code}: ${item.title}.`),
  ].slice(0, 4);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence / AI Companion"
        title="Your operational companion"
        description="A persistent, personal layer across the workspace. It remembers what you are tracking, surfaces what changed and prepares the next decision."
        meta={
          <>
            <StatusIndicator tone="ai" label="Companion ready" />
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              Workspace: {session?.organization?.name ?? "Current organization"}
            </span>
            <span className="border border-success/30 bg-success/10 px-2 py-1 font-mono text-[9px] uppercase tracking-[0.1em] text-success">
              Live model
            </span>
          </>
        }
        actions={
          <Button asChild variant="outline">
            <Link to="/settings">
              Companion settings
              <ArrowUpRight aria-hidden="true" />
            </Link>
          </Button>
        }
      />

      <div className="grid gap-6 xl:grid-cols-[1fr_21rem]">
        <Panel className="flex min-h-[calc(100vh-17rem)] flex-col overflow-hidden">
          <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
            <div className="flex items-center gap-2">
              <MessageSquareText className="size-4 text-primary" aria-hidden="true" />
              <p className="text-sm font-medium">Briefing thread</p>
            </div>
            <span className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
              Private to you
            </span>
          </div>
          <CompanionConversation
            contextLabel={`${openWork.length} open work items, ${pendingApprovals.length} pending approvals and ${production.data.anomalies.length} anomalies`}
          />
        </Panel>

        <div className="space-y-6">
          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="What I'm tracking" description="Context carried between sessions." />
            </div>
            <div className="divide-y">
              {tracking.length === 0 ? (
                <p className="px-4 py-6 text-sm text-muted-foreground">
                  Nothing is flagged for this workspace right now.
                </p>
              ) : null}
              {tracking.map((item) => (
                <div key={item.label} className="px-4 py-3">
                  <p className="text-sm font-medium">{item.label}</p>
                  <div className="mt-1.5 flex items-center gap-2">
                    <StatusIndicator tone={item.tone} label="" compact />
                    <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">{item.detail}</span>
                  </div>
                </div>
              ))}
            </div>
          </Panel>

          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="Suggested next moves" description="Small actions with a clear owner." />
            </div>
            <ul className="divide-y">
              {nextMoves.length === 0 ? (
                <li className="px-4 py-6 text-sm text-muted-foreground">
                  No suggested action is waiting.
                </li>
              ) : null}
              {nextMoves.map((move, index) => (
                <li key={move} className="flex gap-3 px-4 py-3">
                  <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center border font-mono text-[9px] text-muted-foreground">
                    {index + 1}
                  </span>
                  <span className="text-xs leading-5 text-muted-foreground">{move}</span>
                </li>
              ))}
            </ul>
          </Panel>

          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="Memory boundary" description="What the companion can retain." />
            </div>
            <dl className="grid grid-cols-2 gap-4 px-4 py-4">
              <KeyValue label="Scope">Personal</KeyValue>
              <KeyValue label="Tenant">{session?.organization?.name ?? "Current organization"}</KeyValue>
              <KeyValue label="Retention">90 days</KeyValue>
              <KeyValue label="Model">Provider-neutral</KeyValue>
            </dl>
            <div className="flex items-start gap-2 border-t px-4 py-3 text-[11px] leading-5 text-muted-foreground">
              <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-success" aria-hidden="true" />
              Memory is namespaced by organization and user. It never crosses the tenant boundary.
            </div>
          </Panel>

          <div className="flex items-center gap-2 px-1 text-[10px] text-muted-foreground">
            <Clock3 className="size-3" aria-hidden="true" />
            Live workspace data
            <CircleCheck className="ml-auto size-3 text-success" aria-hidden="true" />
          </div>
        </div>
      </div>
    </div>
  );
}
