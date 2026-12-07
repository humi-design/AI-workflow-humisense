import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, CircleCheck, GitBranch, Play, Plus, ShieldCheck, UsersRound } from "lucide-react";
import { useMemo, useState } from "react";

import { DataTable, type DataTableColumn } from "@/components/shell/data-table";
import { Dialog } from "@/components/shell/dialog";
import { FilterBar, FilterSelect } from "@/components/shell/filter-bar";
import { PageHeader } from "@/components/shell/page-header";
import {
  KeyValue,
  MetricStrip,
  Panel,
  SectionHeading,
  StatusLabel,
} from "@/components/shell/presentation";
import { EmptyState, ErrorState, LoadingState } from "@/components/shell/states";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import {
  createAgent,
  fetchAgentRuns,
  fetchAgents,
  fetchProviders,
  fetchWorkflowRuns,
  fetchWorkflows,
  runAgent,
  startWorkflow,
  type AgentDefinition,
  type AgentRun,
} from "@/lib/api/ai";
import { formatRelative } from "@/lib/format";

const STATUS_OPTIONS = [
  { value: "all", label: "All agents" },
  { value: "enabled", label: "Enabled" },
  { value: "disabled", label: "Disabled" },
];

function CreateAgentDialog({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  const [prompt, setPrompt] = useState("You are a careful industrial operations assistant. Never claim a machine failure without evidence. Never execute a write action.");
  const [tools, setTools] = useState("summarize_task,search_knowledge,draft_response");
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () => createAgent({
      key,
      name,
      description: "Tenant-defined operational agent.",
      system_prompt: prompt,
      allowed_tools: tools.split(",").map((item) => item.trim()).filter(Boolean),
    }),
    onSuccess: () => { onSaved(); onClose(); },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Agent could not be created."),
  });
  return (
    <Dialog
      open
      onOpenChange={(next) => { if (!next) onClose(); }}
      title="Create agent"
      description="Agents can read, summarize and draft. Consequential tools always create an approval request."
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={() => mutation.mutate()} disabled={!key.trim() || !name.trim() || mutation.isPending}>Create agent</Button></>}
    >
      <div className="space-y-4">
        {error ? <ErrorState title="Not created" description={error} /> : null}
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block"><span className="eyebrow text-muted-foreground">Key *</span><input value={key} onChange={(event) => setKey(event.target.value)} placeholder="maintenance-triage" className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
          <label className="block"><span className="eyebrow text-muted-foreground">Name *</span><input value={name} onChange={(event) => setName(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
        </div>
        <label className="block"><span className="eyebrow text-muted-foreground">System prompt *</span><textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} rows={5} className="mt-2 w-full border bg-background px-3 py-2 text-sm" /></label>
        <label className="block"><span className="eyebrow text-muted-foreground">Allowed tools</span><input value={tools} onChange={(event) => setTools(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 font-mono text-xs" /></label>
      </div>
    </Dialog>
  );
}

function RunAgentDialog({ agents, onClose, onSaved }: { agents: AgentDefinition[]; onClose: () => void; onSaved: () => void }) {
  const [agentId, setAgentId] = useState(agents[0]?.id ?? "");
  const [input, setInput] = useState("");
  const [taskId, setTaskId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AgentRun | null>(null);
  const mutation = useMutation({
    mutationFn: () => runAgent(agentId, { input_text: input, task_id: taskId || undefined }),
    onSuccess: (run) => { setResult(run); onSaved(); },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Agent run failed."),
  });
  return (
    <Dialog
      open
      onOpenChange={(next) => { if (!next) onClose(); }}
      title="Run agent"
      description="The run uses the organization's configured provider and records every tool step."
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button onClick={() => mutation.mutate()} disabled={!agentId || !input.trim() || mutation.isPending}><Play aria-hidden="true" />Run</Button></>}
    >
      <div className="space-y-4">
        {error ? <ErrorState title="Run failed" description={error} /> : null}
        <label className="block"><span className="eyebrow text-muted-foreground">Agent</span><select value={agentId} onChange={(event) => setAgentId(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm">{agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}</select></label>
        <label className="block"><span className="eyebrow text-muted-foreground">Task ID (optional)</span><input value={taskId} onChange={(event) => setTaskId(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 font-mono text-xs" /></label>
        <label className="block"><span className="eyebrow text-muted-foreground">Input *</span><textarea value={input} onChange={(event) => setInput(event.target.value)} rows={5} className="mt-2 w-full border bg-background px-3 py-2 text-sm" /></label>
        {result ? (
          <div className="border bg-muted/30 p-3">
            <p className="eyebrow text-muted-foreground">Run {result.status}</p>
            <p className="mt-2 whitespace-pre-wrap text-sm">{result.output_text ?? result.error_message ?? "No output."}</p>
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}

function AgentDetail({ agent, onClose, onRun }: { agent: AgentDefinition; onClose: () => void; onRun: () => void }) {
  return (
    <Dialog
      open
      onOpenChange={(next) => { if (!next) onClose(); }}
      title={agent.name}
      description={`${agent.key} · ${agent.provider ?? "organization default"} ${agent.model ?? ""}`}
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button onClick={onRun}><Play aria-hidden="true" />Run</Button></>}
    >
      <p className="text-sm leading-6 text-muted-foreground">{agent.description}</p>
      <dl className="mt-5 grid grid-cols-2 gap-4 border-t pt-4">
        <KeyValue label="Enabled">{agent.enabled ? "Yes" : "No"}</KeyValue>
        <KeyValue label="Max steps">{agent.max_steps}</KeyValue>
        <KeyValue label="Allowed tools">{agent.allowed_tools.join(", ") || "None"}</KeyValue>
        <KeyValue label="Denied tools">{agent.denied_tools.join(", ") || "None"}</KeyValue>
      </dl>
      <div className="mt-5 border border-primary/20 bg-primary/5 px-4 py-3">
        <p className="eyebrow text-primary">Operating boundary</p>
        <p className="mt-2 text-xs leading-5 text-muted-foreground">Consequential tools create approvals. PLC writes, shell commands and raw SQL are permanently denied.</p>
      </div>
    </Dialog>
  );
}

const columns: DataTableColumn<AgentDefinition>[] = [
  {
    key: "agent",
    header: "Agent",
    render: (agent) => (
      <div className="flex items-center gap-3">
        <span className="flex size-8 items-center justify-center border bg-muted/40"><Bot className="size-4 text-muted-foreground" aria-hidden="true" /></span>
        <div><p className="text-sm font-medium">{agent.name}</p><p className="text-[11px] text-muted-foreground">{agent.key}</p></div>
      </div>
    ),
  },
  { key: "model", header: "Model", render: (agent) => <span className="font-mono text-[10px] text-muted-foreground">{agent.provider ?? "default"} · {agent.model ?? "default"}</span> },
  { key: "tools", header: "Tools", render: (agent) => <span className="font-mono text-[10px] text-muted-foreground">{agent.allowed_tools.length} allowed</span> },
  { key: "status", header: "State", render: (agent) => <StatusLabel status={agent.enabled ? "running" : "idle"} /> },
];

export function WorkforcePage() {
  const [statusFilter, setStatusFilter] = useState("all");
  const [selected, setSelected] = useState<AgentDefinition | null>(null);
  const [creating, setCreating] = useState(false);
  const [running, setRunning] = useState(false);
  const queryClient = useQueryClient();
  const agentsQuery = useQuery({ queryKey: ["agents"], queryFn: fetchAgents, retry: false });
  const runsQuery = useQuery({ queryKey: ["agent-runs"], queryFn: fetchAgentRuns, retry: false });
  const providersQuery = useQuery({ queryKey: ["llm-providers"], queryFn: fetchProviders, retry: false });
  const workflowsQuery = useQuery({ queryKey: ["workflows"], queryFn: fetchWorkflows, retry: false });
  const workflowRunsQuery = useQuery({ queryKey: ["workflow-runs"], queryFn: fetchWorkflowRuns, retry: false });
  const startWorkflowMutation = useMutation({
    mutationFn: (workflowId: string) => startWorkflow(workflowId, {}),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["workflow-runs"] }),
  });
  const agents = useMemo(() => agentsQuery.data ?? [], [agentsQuery.data]);
  const runs = runsQuery.data ?? [];
  const providers = providersQuery.data ?? [];
  const workflows = workflowsQuery.data ?? [];
  const workflowRuns = workflowRunsQuery.data ?? [];
  const filtered = useMemo(
    () => agents.filter((agent) => statusFilter === "all" || (statusFilter === "enabled" ? agent.enabled : !agent.enabled)),
    [agents, statusFilter],
  );
  const failedRuns = runs.filter((run) => run.status === "failed").length;
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["agents"] });
    void queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence / AI Workforce"
        title="AI Workforce"
        description="A governed roster of tenant agents. Every run records its provider, tool steps and output."
        meta={<><StatusIndicator tone="ai" label="Live agent registry" /><span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">{agents.length} agents · {providers.length} providers</span></>}
        actions={<><Button variant="outline" onClick={() => setRunning(true)} disabled={agents.length === 0}><Play aria-hidden="true" />Run agent</Button><Button onClick={() => setCreating(true)}><Plus aria-hidden="true" />Create agent</Button></>}
      />

      <MetricStrip
        metrics={[
          { label: "Agents", value: String(agents.length), detail: `${agents.filter((agent) => agent.enabled).length} enabled`, tone: "ai" },
          { label: "Recent runs", value: String(runs.length), detail: "Latest recorded executions", tone: "ok" },
          { label: "Failed runs", value: String(failedRuns), detail: "Inspect error details", tone: failedRuns > 0 ? "warning" : "ok" },
          { label: "Providers", value: String(providers.filter((provider) => provider.enabled).length), detail: "Enabled tenant providers", tone: "ok" },
        ]}
      />

      {agentsQuery.isError ? <ErrorState title="Agents unavailable" description={agentsQuery.error instanceof Error ? agentsQuery.error.message : "The API is unreachable."} /> : null}

      <div className="grid gap-6 xl:grid-cols-[1.5fr_1fr]">
        <Panel>
          <div className="border-b px-4 py-4 sm:px-5">
            <SectionHeading title="Agent roster" description="Tenant-defined agents and their operating limits." action={<UsersRound className="size-4 text-muted-foreground" aria-hidden="true" />} />
            <FilterBar className="mt-4 pb-0" onReset={() => setStatusFilter("all")} activeCount={statusFilter === "all" ? 0 : 1}>
              <FilterSelect value={statusFilter} onChange={setStatusFilter} options={STATUS_OPTIONS} label="Filter agents" />
            </FilterBar>
          </div>
          {agentsQuery.isLoading ? <div className="p-4"><LoadingState rows={4} /></div> : (
            <DataTable columns={columns} rows={filtered} getRowKey={(agent) => agent.id} onRowClick={setSelected} emptyTitle="No agents yet" emptyDescription="Create an agent to give the workforce a bounded role." />
          )}
        </Panel>

        <div className="space-y-6">
          <Panel>
            <div className="border-b px-4 py-4"><SectionHeading title="Recent runs" description="Tool steps and provider output are recorded." action={<CircleCheck className="size-4 text-muted-foreground" aria-hidden="true" />} /></div>
            <div className="divide-y">
              {runs.slice(0, 8).map((run) => (
                <div key={run.id} className="px-4 py-3">
                  <div className="flex items-center justify-between gap-3"><StatusLabel status={run.status} /><span className="font-mono text-[9px] text-muted-foreground">{formatRelative(run.created_at)}</span></div>
                  <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">{run.output_text ?? run.error_message ?? run.input_text}</p>
                </div>
              ))}
              {runs.length === 0 && !runsQuery.isLoading ? <EmptyState title="No runs yet" description="Run an agent to see its recorded output." /> : null}
            </div>
          </Panel>
          <Panel>
            <div className="border-b px-4 py-4"><SectionHeading title="Governance" description="Controls enforced by the backend." action={<ShieldCheck className="size-4 text-muted-foreground" aria-hidden="true" />} /></div>
            <ul className="space-y-3 px-4 py-4 text-xs leading-5 text-muted-foreground">
              <li>Organization scope is derived from the authenticated session, never from a header.</li>
              <li>Consequential tools create approval requests instead of executing.</li>
              <li>PLC writes, shell commands and raw SQL are permanently denied.</li>
              <li>Every run and tool step is auditable with a trace ID.</li>
            </ul>
          </Panel>
        </div>
      </div>

      <Panel>
        <div className="border-b px-4 py-4 sm:px-5">
          <SectionHeading
            title="Workflow definitions"
            description="Ordered, tenant-scoped automation steps with recorded runs."
            action={<GitBranch className="size-4 text-muted-foreground" aria-hidden="true" />}
          />
        </div>
        {workflowsQuery.isLoading ? (
          <div className="p-4"><LoadingState rows={3} /></div>
        ) : workflows.length === 0 ? (
          <EmptyState title="No workflows yet" description="Workflow definitions created through the API appear here." />
        ) : (
          <div className="divide-y">
            {workflows.map((workflow) => {
              const latestRun = workflowRuns.find((run) => run.workflow_id === workflow.id);
              return (
                <div key={workflow.id} className="grid gap-3 px-4 py-4 sm:grid-cols-[1fr_auto] sm:items-center sm:px-5">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-medium">{workflow.name}</p>
                      <StatusLabel status={workflow.enabled ? "enabled" : "disabled"} />
                      <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">v{workflow.version}</span>
                    </div>
                    <p className="mt-1 font-mono text-[10px] text-muted-foreground">
                      {workflow.key} · {workflow.definition.steps?.length ?? 0} steps
                      {latestRun ? ` · last run ${latestRun.status} ${formatRelative(latestRun.created_at)}` : " · never run"}
                    </p>
                    {startWorkflowMutation.isError ? (
                      <p className="mt-1 text-xs text-destructive">
                        {startWorkflowMutation.error instanceof Error ? startWorkflowMutation.error.message : "Workflow could not be started."}
                      </p>
                    ) : null}
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={!workflow.enabled || startWorkflowMutation.isPending}
                    onClick={() => startWorkflowMutation.mutate(workflow.id)}
                  >
                    <Play aria-hidden="true" />
                    Run
                  </Button>
                </div>
              );
            })}
          </div>
        )}
      </Panel>

      {selected ? <AgentDetail agent={selected} onClose={() => setSelected(null)} onRun={() => { setSelected(null); setRunning(true); }} /> : null}
      {creating ? <CreateAgentDialog onClose={() => setCreating(false)} onSaved={refresh} /> : null}
      {running ? <RunAgentDialog agents={agents} onClose={() => setRunning(false)} onSaved={refresh} /> : null}
    </div>
  );
}
