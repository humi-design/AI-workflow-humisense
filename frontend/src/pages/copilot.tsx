import { ArrowUpRight, CircleCheck, ScanLine, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";

import { CompanionConversation } from "@/components/companion/companion-conversation";
import { PageHeader } from "@/components/shell/page-header";
import { KeyValue, Panel, SectionHeading } from "@/components/shell/presentation";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import { copilotPrompts } from "@/lib/demo-data";

const GUARDRAILS = [
  "Approvals remain human decisions.",
  "Write actions require an approval record.",
  "Tenant scope comes from the signed session.",
];

export function CopilotPage() {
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
              Context: Line 3 · WI-2481
            </span>
            <span className="border border-warning/30 bg-warning/10 px-2 py-1 font-mono text-[9px] uppercase tracking-[0.1em] text-warning-foreground dark:text-warning">
              Demo conversation
            </span>
          </>
        }
        actions={
          <Button asChild variant="outline">
            <Link to="/inbox">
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
              <p className="text-sm font-medium">Line 3 investigation</p>
            </div>
            <span className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">
              Session 04 · 12:08
            </span>
          </div>
          <CompanionConversation
            contextLabel="Line 3, work item WI-2481 and the last 50 torque readings"
            suggestions={copilotPrompts}
            className="min-h-0"
          />
        </Panel>

        <div className="space-y-6">
          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="Current context" description="What the copilot can see." />
            </div>
            <dl className="grid grid-cols-2 gap-4 px-4 py-4">
              <KeyValue label="Asset">Line 3 · Fastening 3B</KeyValue>
              <KeyValue label="Work item">WI-2481</KeyValue>
              <KeyValue label="Owner">J. Ortiz</KeyValue>
              <KeyValue label="Signal">Torque +4.2%</KeyValue>
            </dl>
            <div className="border-t px-4 py-3">
              <StatusIndicator tone="warning" label="Batch release paused" />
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
              “What evidence would let me release batch A-1842 safely?”
            </p>
            <Button asChild variant="ghost" size="sm" className="mt-2 px-0">
              <Link to="/inbox?approval=ap_117">
                Open the approval
                <ArrowUpRight aria-hidden="true" />
              </Link>
            </Button>
          </Panel>
        </div>
      </div>
    </div>
  );
}
