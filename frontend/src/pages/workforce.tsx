import { ArrowUpRight, Bot, CircleCheck, ShieldCheck, UsersRound } from "lucide-react";
import { useMemo, useState } from "react";

import { useShell } from "@/components/layout/shell-context";
import { DataTable, type DataTableColumn } from "@/components/shell/data-table";
import { Dialog } from "@/components/shell/dialog";
import { FilterBar, FilterSelect } from "@/components/shell/filter-bar";
import { PageHeader } from "@/components/shell/page-header";
import {
  KeyValue,
  MetricStrip,
  Panel,
  ProgressBar,
  SectionHeading,
  StatusLabel,
} from "@/components/shell/presentation";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import { demoAgents, type Agent } from "@/lib/demo-data";

const STATUS_OPTIONS = [
  { value: "all", label: "All agent states" },
  { value: "running", label: "Running" },
  { value: "attention", label: "Needs attention" },
  { value: "idle", label: "Idle" },
];

function AgentDialog({ agent, onClose }: { agent: Agent; onClose: () => void }) {
  const { openCompanion } = useShell();
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={agent.name}
      description={`${agent.role} · ${agent.model}`}
      footer={
        <>
          <Button
            variant="outline"
            onClick={() => {
              onClose();
              openCompanion(`${agent.name} agent`);
            }}
          >
            Ask Companion
          </Button>
          <Button onClick={onClose}>Close</Button>
        </>
      }
    >
      <p className="text-sm leading-6 text-muted-foreground">{agent.description}</p>
      <dl className="mt-5 grid grid-cols-2 gap-4 border-t pt-4">
        <KeyValue label="State">{agent.status}</KeyValue>
        <KeyValue label="Success rate">{agent.successRate}%</KeyValue>
        <KeyValue label="Work handled">{agent.handled}</KeyValue>
        <KeyValue label="Last run">{agent.lastRun}</KeyValue>
      </dl>
      <div className="mt-5 border border-primary/20 bg-primary/5 px-4 py-3">
        <p className="eyebrow text-primary">Operating boundary</p>
        <p className="mt-2 text-xs leading-5 text-muted-foreground">
          This agent can draft, classify and recommend. Any write action must pass through the
          approval service and leave an audit record.
        </p>
      </div>
    </Dialog>
  );
}

const columns: DataTableColumn<Agent>[] = [
  {
    key: "agent",
    header: "Agent",
    className: "min-w-[15rem]",
    render: (agent) => (
      <div className="flex items-center gap-3">
        <span className="flex size-8 items-center justify-center border bg-muted/40">
          <Bot className="size-4 text-muted-foreground" aria-hidden="true" />
        </span>
        <div>
          <p className="text-sm font-medium">{agent.name}</p>
          <p className="text-[11px] text-muted-foreground">{agent.role}</p>
        </div>
      </div>
    ),
  },
  {
    key: "model",
    header: "Model",
    render: (agent) => <span className="font-mono text-[10px] text-muted-foreground">{agent.model}</span>,
  },
  {
    key: "status",
    header: "State",
    render: (agent) => <StatusLabel status={agent.status} />,
  },
  {
    key: "success",
    header: "Success",
    render: (agent) => (
      <div className="flex items-center gap-2">
        <ProgressBar
          value={agent.successRate}
          tone={agent.successRate >= 95 ? "success" : "warning"}
          className="w-16"
          label={`${agent.name} success`}
        />
        <span className="font-mono text-[10px] text-muted-foreground">{agent.successRate}%</span>
      </div>
    ),
  },
  {
    key: "handled",
    header: "Handled",
    render: (agent) => <span className="font-mono text-[10px] text-muted-foreground">{agent.handled}</span>,
  },
  {
    key: "last",
    header: "Last run",
    render: (agent) => <span className="whitespace-nowrap font-mono text-[10px] text-muted-foreground">{agent.lastRun}</span>,
  },
];

export function WorkforcePage() {
  const [statusFilter, setStatusFilter] = useState("all");
  const [selected, setSelected] = useState<Agent | null>(null);
  const filtered = useMemo(
    () => demoAgents.filter((agent) => statusFilter === "all" || agent.status === statusFilter),
    [statusFilter],
  );
  const active = demoAgents.filter((agent) => agent.status === "running").length;
  const attention = demoAgents.filter((agent) => agent.status === "attention").length;
  const averageSuccess = Math.round(
    demoAgents.reduce((sum, agent) => sum + agent.successRate, 0) / demoAgents.length,
  );

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence / AI Workforce"
        title="AI Workforce"
        description="A governed roster of agents that classify, investigate and prepare work. Capacity is visible; authority stays bounded."
        meta={
          <>
            <StatusIndicator tone="ai" label="Agent runtime scaffolded" />
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              Demo roster · 4 agents
            </span>
          </>
        }
        actions={
          <Button variant="outline" onClick={() => setStatusFilter("attention")}>
            <ShieldCheck aria-hidden="true" />
            Review attention
          </Button>
        }
      />

      <MetricStrip
        metrics={[
          { label: "Active agents", value: `${active}/${demoAgents.length}`, detail: "Currently running", tone: "ai" },
          { label: "Needs attention", value: String(attention), detail: "Review before the next shift", tone: attention > 0 ? "warning" : "ok" },
          { label: "Average success", value: `${averageSuccess}%`, detail: "Across the demo roster", tone: "ok" },
          { label: "Human approvals", value: "2", detail: "Agent work waiting for a decision", tone: "warning" },
        ]}
      />

      <div className="grid gap-6 xl:grid-cols-[1.5fr_1fr]">
        <Panel>
          <div className="border-b px-4 py-4 sm:px-5">
            <SectionHeading
              title="Agent roster"
              description="Who is working, what they can do and how reliably they do it."
              action={<UsersRound className="size-4 text-muted-foreground" aria-hidden="true" />}
            />
            <FilterBar className="mt-4 pb-0" onReset={() => setStatusFilter("all")} activeCount={statusFilter === "all" ? 0 : 1}>
              <FilterSelect value={statusFilter} onChange={setStatusFilter} options={STATUS_OPTIONS} label="Filter by agent state" />
            </FilterBar>
          </div>
          <DataTable
            columns={columns}
            rows={filtered}
            getRowKey={(agent) => agent.id}
            onRowClick={setSelected}
            emptyTitle="No agents in this state"
            emptyDescription="Change the state filter to see the rest of the roster."
          />
        </Panel>

        <div className="space-y-6">
          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="Capacity" description="Where the workforce is spending its attention." />
            </div>
            <div className="space-y-4 px-4 py-4">
              {[
                { label: "Triage", value: 72, detail: "Maintenance and quality signals" },
                { label: "Investigation", value: 48, detail: "Evidence gathering and summaries" },
                { label: "Drafting", value: 31, detail: "Notes, handovers and responses" },
              ].map((item) => (
                <div key={item.label}>
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-xs font-medium">{item.label}</span>
                    <span className="font-mono text-[10px] text-muted-foreground">{item.value}%</span>
                  </div>
                  <ProgressBar value={item.value} tone="primary" className="mt-2" label={`${item.label} capacity`} />
                  <p className="mt-1.5 text-[11px] text-muted-foreground">{item.detail}</p>
                </div>
              ))}
            </div>
          </Panel>

          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading title="Governance" description="The controls that keep the workforce safe." />
            </div>
            <ul className="space-y-3 px-4 py-4">
              {[
                "Every agent runs inside one organization boundary.",
                "No agent can approve its own proposed action.",
                "Model provider is selected by policy, not by the agent.",
                "Every run records status, cost and trace identifiers.",
              ].map((item) => (
                <li key={item} className="flex items-start gap-2 text-xs leading-5 text-muted-foreground">
                  <CircleCheck className="mt-0.5 size-3.5 shrink-0 text-success" aria-hidden="true" />
                  {item}
                </li>
              ))}
            </ul>
            <div className="border-t px-4 py-3">
              <Button variant="ghost" size="sm" className="px-0" disabled title="Agent configuration arrives with the agent runtime.">
                Configure agents
                <ArrowUpRight aria-hidden="true" />
              </Button>
            </div>
          </Panel>
        </div>
      </div>

      {selected ? <AgentDialog agent={selected} onClose={() => setSelected(null)} /> : null}
    </div>
  );
}
