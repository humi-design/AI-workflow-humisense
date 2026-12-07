import { ArrowUpRight, CircleCheck, ScanLine, ShieldCheck } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";

import { CompanionConversation } from "@/components/companion/companion-conversation";
import { PageHeader } from "@/components/shell/page-header";
import { KeyValue, Panel, SectionHeading } from "@/components/shell/presentation";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import { useApprovals, useProduction, useWorkItems } from "@/lib/hooks/use-workspace-data";

const SUGGESTIONS = [
  "Summarize this work item and its risk.",
  "What evidence would support the next decision?",
  "Which related signals should I inspect?",
];

const GUARDRAILS = [
  "Approvals remain human decisions.",
  "Write actions require an approval record.",
  "Tenant scope comes from the signed session.",
];

export function CopilotPage() {
  const [params] = useSearchParams();
  const work = useWorkItems();
  const approvals = useApprovals();
  const production = useProduction();
  const openWork = work.data.filter((item) => !["completed", "cancelled", "rejected"].includes(item.status));
  const selected = work.data.find((item) => item.id === params.get("work")) ?? openWork[0];
  const pendingApproval = approvals.data.find((approval) => approval.status === "pending");
  const contextLabel = selected
    ? `work item ${selected.code} "${selected.title}", priority ${selected.priority}, status ${selected.status}, category ${selected.category}, ${production.data.anomalies.length} anomalies and ${approvals.data.length} approvals`
    : `the workspace with ${openWork.length} open work items, ${approvals.data.length} approvals and ${production.data.anomalies.length} anomalies`;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence / Industrial Copilot"
        title="Industrial Copilot"
        description="A grounded operating assistant for the plant. It reads work items, asset context and approvals, then proposes the next step without taking unilateral action."
        meta={
          <>
            <StatusIndicator tone="ai" label="Companion ready" />
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              Context: {selected ? selected.code : "Workspace"}
            </span>
            <span className="border border-success/30 bg-success/10 px-2 py-1 font-mono text-[9px] uppercase tracking-[0.1em] text-success">
              Live model
            </span>
          </>
        }
        actions={
          <Button asChild variant="outline">
            <Link to={selected ? `/inbox?work=${selected.id}` : "/inbox"}>
              Open work item
              <ArrowUpRight aria-hidden="true" />
            </Link>
          </Button>
        }
      />

      <div className="grid gap-6 xl:grid-cols-[1fr_20rem]">
        <Panel className="flex min-h-[calc(100vh-17rem)] flex-col overflow-hidden">
          <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
            <div className="flex items-center gap-2">
              <ScanLine className="size-4 text-primary" aria-hidden="true" />
              <p className="text-sm font-medium">{selected ? selected.title : "Workspace investigation"}</p>
            </div>
            <span className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
              {selected ? selected.status.replaceAll("_", " ") : "No work item selected"}
            </span>
          </div>
          <CompanionConversation
            contextLabel={contextLabel}
            suggestions={SUGGESTIONS}
            className="min-h-0"
          />
        </Panel>

        <div className="space-y-6">
          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="Current context" description="What the copilot can see." />
            </div>
            {selected ? (
              <dl className="grid grid-cols-2 gap-4 px-4 py-4">
                <KeyValue label="Work item">{selected.code}</KeyValue>
                <KeyValue label="Priority">{selected.priority}</KeyValue>
                <KeyValue label="Owner">{selected.owner}</KeyValue>
                <KeyValue label="Category">{selected.category}</KeyValue>
              </dl>
            ) : (
              <p className="px-4 py-6 text-sm text-muted-foreground">
                No work item is available to ground this conversation.
              </p>
            )}
            <div className="border-t px-4 py-3">
              <StatusIndicator
                tone={production.data.anomalies.length > 0 ? "warning" : "ok"}
                label={`${production.data.anomalies.length} open anomalies`}
              />
            </div>
          </Panel>

          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="Guardrails" description="Hard limits for every response." />
            </div>
            <ul className="space-y-3 px-4 py-4">
              {GUARDRAILS.map((guardrail) => (
                <li key={guardrail} className="flex items-start gap-2 text-xs leading-5 text-muted-foreground">
                  <CircleCheck className="mt-0.5 size-3.5 shrink-0 text-success" aria-hidden="true" />
                  {guardrail}
                </li>
              ))}
            </ul>
            <div className="flex items-center gap-2 border-t px-4 py-3 text-[10px] text-muted-foreground">
              <ShieldCheck className="size-3.5" aria-hidden="true" />
              Provider-neutral · audit-ready
            </div>
          </Panel>

          <Panel className="px-4 py-4">
            <p className="eyebrow text-muted-foreground">Good next question</p>
            <p className="mt-2 text-sm leading-6">
              “What evidence supports the next decision on this work item?”
            </p>
            <Button asChild variant="ghost" size="sm" className="mt-2 px-0">
              <Link to={pendingApproval ? `/inbox?approval=${pendingApproval.id}` : "/inbox"}>
                {pendingApproval ? "Open the pending approval" : "Open the inbox"}
                <ArrowUpRight aria-hidden="true" />
              </Link>
            </Button>
          </Panel>
        </div>
      </div>
    </div>
  );
}
