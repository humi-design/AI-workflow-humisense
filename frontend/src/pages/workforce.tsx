import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  CheckCircle2,
  ClipboardCheck,
  GitBranch,
  Pause,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
  UsersRound,
} from "lucide-react";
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
  SectionHeading,
  StatusLabel,
} from "@/components/shell/presentation";
import { EmptyState, ErrorState, LoadingState } from "@/components/shell/states";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { Button } from "@/components/ui/button";
import {
  cancelWorkforceRun,
  createWorkforceAgent,
  decideWorkforceApproval,
  editWorkforceApproval,
  fetchWorkforceAgents,
  fetchWorkforceApproval,
  fetchWorkforceApprovals,
  fetchWorkforceOverview,
  fetchWorkforceRun,
  fetchWorkforceRuns,
  fetchWorkforceTools,
  installDefaultAgents,
  reassignWorkforceApproval,
  requestWorkforceApprovalRevision,
  resumeWorkforceRun,
  retryWorkforceRun,
  startWorkforceRun,
  updateWorkforceAgent,
  type WorkforceAgent,
  type WorkforceApproval,
  type WorkforceRun,
  type WorkforceRunDetail,
  type WorkforceStep,
} from "@/lib/api/workforce";
import { formatRelative } from "@/lib/format";

const RUN_FILTERS = [
  { value: "all", label: "All executions" },
  { value: "awaiting_approval", label: "Awaiting approval" },
  { value: "awaiting_employee", label: "Awaiting employee" },
  { value: "completed", label: "Completed" },
  { value: "failed", label: "Failed" },
  { value: "partially_completed", label: "Partially completed" },
  { value: "cancelled", label: "Cancelled" },
];

const APPROVAL_FILTERS = [
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: "all", label: "All approvals" },
];

const AGENT_FILTERS = [
  { value: "all", label: "All agents" },
  { value: "active", label: "Active" },
  { value: "paused", label: "Paused" },
  { value: "disabled", label: "Disabled" },
];

type Tab = "roster" | "runs" | "approvals";

function JsonBlock({ value }: { value: unknown }) {
  return (
    <pre className="max-h-64 overflow-auto border bg-muted/30 p-3 font-mono text-[10px] leading-5">
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function CreateAgentDialog({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  const [agentType, setAgentType] = useState("general_assistant");
  const [prompt, setPrompt] = useState(
    "You are a careful industrial operations assistant. Use only authorized tools. Never claim a machine failure without evidence. Never execute a consequential action without approval.",
  );
  const [tools, setTools] = useState("read_task,search_knowledge,prepare_report");
  const [permissions, setPermissions] = useState("work.read,industrial.read");
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () =>
      createWorkforceAgent({
        key,
        name,
        agent_type: agentType,
        description: "Tenant-defined operational agent.",
        system_prompt: prompt,
        allowed_tools: tools
          .split(",")
          .map((item) => item.trim())
          .filter(Boolean),
        permission_scope: permissions
          .split(",")
          .map((item) => item.trim())
          .filter(Boolean),
      }),
    onSuccess: () => {
      onSaved();
      onClose();
    },
    onError: (mutationError) =>
      setError(
        mutationError instanceof Error ? mutationError.message : "Agent could not be created.",
      ),
  });
  return (
    <Dialog
      open
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      title="Create workforce agent"
      description="The backend removes permanently denied tools and validates every permission code."
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button
            onClick={() => mutation.mutate()}
            disabled={!key.trim() || !name.trim() || mutation.isPending}
          >
            Create agent
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {error ? <ErrorState title="Not created" description={error} /> : null}
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block">
            <span className="eyebrow text-muted-foreground">Key *</span>
            <input
              value={key}
              onChange={(event) => setKey(event.target.value)}
              placeholder="quality-triage"
              className="mt-2 h-10 w-full border bg-background px-3 text-sm"
            />
          </label>
          <label className="block">
            <span className="eyebrow text-muted-foreground">Name *</span>
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              className="mt-2 h-10 w-full border bg-background px-3 text-sm"
            />
          </label>
        </div>
        <label className="block">
          <span className="eyebrow text-muted-foreground">Agent type</span>
          <select
            value={agentType}
            onChange={(event) => setAgentType(event.target.value)}
            className="mt-2 h-10 w-full border bg-background px-3 text-sm"
          >
            <option value="production">Production</option>
            <option value="industrial_investigation">Industrial investigation</option>
            <option value="maintenance_support">Maintenance support</option>
            <option value="reporting">Reporting</option>
            <option value="email_communication">Email and communication</option>
            <option value="data_analysis">Data analysis</option>
            <option value="general_assistant">General assistant</option>
          </select>
        </label>
        <label className="block">
          <span className="eyebrow text-muted-foreground">System prompt *</span>
          <textarea
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            rows={5}
            className="mt-2 w-full border bg-background px-3 py-2 text-sm"
          />
        </label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block">
            <span className="eyebrow text-muted-foreground">Allowed tools</span>
            <textarea
              value={tools}
              onChange={(event) => setTools(event.target.value)}
              rows={3}
              className="mt-2 w-full border bg-background px-3 py-2 font-mono text-xs"
            />
          </label>
          <label className="block">
            <span className="eyebrow text-muted-foreground">Permission scope</span>
            <textarea
              value={permissions}
              onChange={(event) => setPermissions(event.target.value)}
              rows={3}
              className="mt-2 w-full border bg-background px-3 py-2 font-mono text-xs"
            />
          </label>
        </div>
      </div>
    </Dialog>
  );
}

function RunDialog({
  agents,
  onClose,
  onSaved,
}: {
  agents: WorkforceAgent[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [agentId, setAgentId] = useState(agents[0]?.id ?? "");
  const [input, setInput] = useState("");
  const [taskId, setTaskId] = useState("");
  const [context, setContext] = useState("{}");
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<WorkforceRun | null>(null);
  const mutation = useMutation({
    mutationFn: () => {
      let parsed: Record<string, unknown> = {};
      if (context.trim()) {
        try {
          parsed = asRecord(JSON.parse(context));
        } catch {
          throw new Error("Context must be a valid JSON object.");
        }
      }
      return startWorkforceRun({
        agent_id: agentId,
        input_text: input,
        context: parsed,
        task_id: taskId || undefined,
      });
    },
    onSuccess: (run) => {
      setResult(run);
      onSaved();
    },
    onError: (mutationError) =>
      setError(
        mutationError instanceof Error ? mutationError.message : "The run could not start.",
      ),
  });
  return (
    <Dialog
      open
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      title="Start workforce execution"
      description="The agent understands the request, plans bounded steps, executes authorized tools and verifies every result."
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Close
          </Button>
          <Button
            onClick={() => mutation.mutate()}
            disabled={!agentId || !input.trim() || mutation.isPending}
          >
            <Play aria-hidden="true" />
            Start execution
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {error ? <ErrorState title="Execution not started" description={error} /> : null}
        <label className="block">
          <span className="eyebrow text-muted-foreground">Agent</span>
          <select
            value={agentId}
            onChange={(event) => setAgentId(event.target.value)}
            className="mt-2 h-10 w-full border bg-background px-3 text-sm"
          >
            {agents.map((agent) => (
              <option key={agent.id} value={agent.id}>
                {agent.name} · {agent.agent_type}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="eyebrow text-muted-foreground">Task ID (optional)</span>
          <input
            value={taskId}
            onChange={(event) => setTaskId(event.target.value)}
            className="mt-2 h-10 w-full border bg-background px-3 font-mono text-xs"
          />
        </label>
        <label className="block">
          <span className="eyebrow text-muted-foreground">Request *</span>
          <textarea
            value={input}
            onChange={(event) => setInput(event.target.value)}
            rows={5}
            placeholder="Prepare a production report for Line A and create a follow-up task."
            className="mt-2 w-full border bg-background px-3 py-2 text-sm"
          />
        </label>
        <label className="block">
          <span className="eyebrow text-muted-foreground">Context (JSON)</span>
          <textarea
            value={context}
            onChange={(event) => setContext(event.target.value)}
            rows={5}
            placeholder='{"machine_id":"...","recipient_email":"...","assigned_employee_id":"..."}'
            className="mt-2 w-full border bg-background px-3 py-2 font-mono text-xs"
          />
        </label>
        {result ? (
          <div className="border bg-muted/30 p-3">
            <div className="flex items-center gap-2">
              <StatusLabel status={result.status} />
              <span className="font-mono text-[10px] text-muted-foreground">{result.id}</span>
            </div>
            <p className="mt-2 whitespace-pre-wrap text-sm">
              {result.output_text ??
                result.error_message ??
                "The run is waiting for the next step."}
            </p>
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}

function AgentDetailDialog({
  agent,
  onClose,
  onRun,
  onSaved,
}: {
  agent: WorkforceAgent;
  onClose: () => void;
  onRun: () => void;
  onSaved: () => void;
}) {
  const mutation = useMutation({
    mutationFn: () =>
      updateWorkforceAgent(agent.id, {
        status: agent.status === "active" ? "paused" : "active",
        enabled: agent.status !== "active",
      }),
    onSuccess: () => {
      onSaved();
      onClose();
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      title={agent.name}
      description={`${agent.key} · ${agent.agent_type} · ${
        agent.is_system ? "default agent" : "tenant agent"
      }`}
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Close
          </Button>
          <Button variant="outline" onClick={() => mutation.mutate()} disabled={mutation.isPending}>
            {agent.status === "active" ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}
            {agent.status === "active" ? "Pause" : "Activate"}
          </Button>
          <Button onClick={onRun} disabled={!agent.enabled}>
            <Play aria-hidden="true" />
            Run
          </Button>
        </>
      }
    >
      <div className="space-y-5">
        <p className="text-sm leading-6 text-muted-foreground">{agent.description}</p>
        <div>
          <p className="eyebrow text-muted-foreground">Responsibilities</p>
          <ul className="mt-2 space-y-1 text-sm">
            {agent.responsibilities.map((item) => (
              <li key={item} className="flex gap-2">
                <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden="true" />
                {item}
              </li>
            ))}
          </ul>
        </div>
        <dl className="grid grid-cols-2 gap-4 border-t pt-4">
          <KeyValue label="State">
            <StatusLabel status={agent.enabled ? "active" : agent.status} />
          </KeyValue>
          <KeyValue label="Runs">{agent.run_count}</KeyValue>
          <KeyValue label="Active">{agent.active_runs}</KeyValue>
          <KeyValue label="Failed">{agent.failed_runs}</KeyValue>
          <KeyValue label="Last run">
            {agent.last_run_at ? formatRelative(agent.last_run_at) : "Never"}
          </KeyValue>
          <KeyValue label="Max steps">{agent.max_steps}</KeyValue>
        </dl>
        <div>
          <p className="eyebrow text-muted-foreground">Allowed tools</p>
          <p className="mt-2 font-mono text-[10px] leading-5">
            {agent.allowed_tools.join(", ") || "None"}
          </p>
        </div>
        <div>
          <p className="eyebrow text-muted-foreground">Permission scope</p>
          <p className="mt-2 font-mono text-[10px] leading-5">
            {agent.permission_scope.join(", ") || "None"}
          </p>
        </div>
        <div>
          <p className="eyebrow text-muted-foreground">Execution limits</p>
          <JsonBlock value={agent.execution_limits} />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <p className="eyebrow text-muted-foreground">Input schema</p>
            <JsonBlock value={agent.input_schema} />
          </div>
          <div>
            <p className="eyebrow text-muted-foreground">Output schema</p>
            <JsonBlock value={agent.output_schema} />
          </div>
        </div>
        <div className="border border-primary/20 bg-primary/5 px-4 py-3">
          <p className="eyebrow text-primary">Operating boundary</p>
          <p className="mt-2 text-xs leading-5 text-muted-foreground">
            Consequential tools create an approval for the exact action and parameters. PLC writes,
            shell commands, raw SQL and credential reads are permanently denied.
          </p>
        </div>
      </div>
    </Dialog>
  );
}

function StepRow({ step }: { step: WorkforceStep }) {
  return (
    <div className="border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="font-mono text-[10px] text-muted-foreground">
            {String(step.step_number).padStart(2, "0")}
          </span>
          <p className="text-sm font-medium">{step.title ?? step.step_key ?? step.tool}</p>
        </div>
        <div className="flex items-center gap-2">
          {step.verified ? (
            <span className="inline-flex items-center gap-1 font-mono text-[9px] uppercase tracking-[0.1em] text-primary">
              <ShieldCheck className="size-3" aria-hidden="true" />
              Verified
            </span>
          ) : null}
          <StatusLabel status={step.status} />
        </div>
      </div>
      <p className="mt-1 font-mono text-[10px] text-muted-foreground">
        {step.tool} · attempt {step.attempt}/{step.max_attempts} · risk {step.risk_level}
        {step.requires_approval ? " · approval required" : ""}
      </p>
      {step.error_message ? (
        <p className="mt-2 text-xs text-destructive">{step.error_message}</p>
      ) : null}
      {step.verification_json.status ? (
        <p className="mt-1 text-[11px] text-muted-foreground">
          Verification: {String(step.verification_json.status)} via{" "}
          {String(step.verification_json.method ?? "recorded method")}
        </p>
      ) : null}
      {Object.keys(step.output_json).length ? (
        <details className="mt-2">
          <summary className="cursor-pointer font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
            Output and evidence
          </summary>
          <div className="mt-2">
            <JsonBlock value={step.output_json} />
            {step.evidence_json.length ? <JsonBlock value={step.evidence_json} /> : null}
          </div>
        </details>
      ) : null}
    </div>
  );
}

function RunDetailDialog({
  runId,
  onClose,
  onChanged,
}: {
  runId: string;
  onClose: () => void;
  onChanged: () => void;
}) {
  const detailQuery = useQuery({
    queryKey: ["workforce-run", runId],
    queryFn: () => fetchWorkforceRun(runId),
    retry: false,
  });
  const [note, setNote] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const action = useMutation({
    mutationFn: async (kind: "cancel" | "resume" | "retry") => {
      if (kind === "cancel") return cancelWorkforceRun(runId);
      if (kind === "resume") return resumeWorkforceRun(runId, note);
      return retryWorkforceRun(runId);
    },
    onSuccess: () => {
      setActionError(null);
      onChanged();
      void detailQuery.refetch();
    },
    onError: (mutationError) =>
      setActionError(
        mutationError instanceof Error ? mutationError.message : "The action failed.",
      ),
  });
  const detail: WorkforceRunDetail | undefined = detailQuery.data;
  return (
    <Dialog
      open
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      title={detail?.goal ?? "Execution detail"}
      description={detail ? `${detail.agent_name ?? detail.agent.name} · ${detail.id}` : runId}
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Close
          </Button>
          {detail?.status === "awaiting_employee" ? (
            <Button onClick={() => action.mutate("resume")} disabled={action.isPending}>
              <Play aria-hidden="true" />
              Resume after employee
            </Button>
          ) : null}
          {detail && ["failed", "partially_completed"].includes(detail.status) ? (
            <Button
              variant="outline"
              onClick={() => action.mutate("retry")}
              disabled={action.isPending}
            >
              <RefreshCw aria-hidden="true" />
              Retry failed steps
            </Button>
          ) : null}
          {detail && !["completed", "failed", "rejected", "cancelled"].includes(detail.status) ? (
            <Button
              variant="outline"
              onClick={() => action.mutate("cancel")}
              disabled={action.isPending}
            >
              Cancel
            </Button>
          ) : null}
        </>
      }
    >
      {detailQuery.isLoading ? <LoadingState rows={4} /> : null}
      {detailQuery.isError ? (
        <ErrorState
          title="Execution unavailable"
          description={
            detailQuery.error instanceof Error ? detailQuery.error.message : "The API is unreachable."
          }
        />
      ) : null}
      {detail ? (
        <div className="space-y-5">
          {actionError ? <ErrorState title="Action failed" description={actionError} /> : null}
          <div className="flex flex-wrap items-center gap-3">
            <StatusLabel status={detail.status} />
            <span className="font-mono text-[10px] text-muted-foreground">
              risk {detail.risk_level} · task {detail.task_id ?? "none"} · trace{" "}
              {detail.trace_id.slice(0, 12)}
            </span>
          </div>
          {detail.status === "awaiting_employee" ? (
            <label className="block border bg-muted/20 p-3">
              <span className="eyebrow text-muted-foreground">Employee completion note</span>
              <textarea
                value={note}
                onChange={(event) => setNote(event.target.value)}
                rows={2}
                className="mt-2 w-full border bg-background px-3 py-2 text-sm"
              />
            </label>
          ) : null}
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <p className="eyebrow text-muted-foreground">Task understanding</p>
              <JsonBlock value={detail.understanding_json} />
            </div>
            <div>
              <p className="eyebrow text-muted-foreground">Plan</p>
              <JsonBlock value={detail.plan_json} />
            </div>
          </div>
          <div>
            <p className="eyebrow text-muted-foreground">Steps and verification</p>
            <div className="mt-2 space-y-2">
              {detail.steps.map((step) => (
                <StepRow key={step.id} step={step} />
              ))}
              {detail.steps.length === 0 ? (
                <EmptyState title="No steps" description="The plan has no recorded steps." />
              ) : null}
            </div>
          </div>
          {detail.approvals.length ? (
            <div>
              <p className="eyebrow text-muted-foreground">Approvals</p>
              <div className="mt-2 space-y-2">
                {detail.approvals.map((approval) => (
                  <div key={approval.id} className="flex items-center justify-between gap-3 border p-3">
                    <div>
                      <p className="text-sm font-medium">{approval.proposed_action}</p>
                      <p className="font-mono text-[10px] text-muted-foreground">
                        v{approval.version} · {approval.status} · {approval.id}
                      </p>
                    </div>
                    <StatusLabel status={approval.status} />
                  </div>
                ))}
              </div>
            </div>
          ) : null}
          <div>
            <p className="eyebrow text-muted-foreground">Result</p>
            <JsonBlock value={detail.result_json} />
          </div>
          <div>
            <p className="eyebrow text-muted-foreground">Audit trail</p>
            <div className="mt-2 max-h-56 divide-y overflow-auto border">
              {detail.audit_events.map((event) => (
                <div key={event.id} className="flex items-center justify-between gap-3 px-3 py-2">
                  <div className="min-w-0">
                    <p className="font-mono text-[10px]">{event.action}</p>
                    <p className="truncate text-[10px] text-muted-foreground">
                      {event.actor_type} · {event.result ?? "recorded"}
                    </p>
                  </div>
                  <span className="shrink-0 font-mono text-[9px] text-muted-foreground">
                    {formatRelative(event.occurred_at)}
                  </span>
                </div>
              ))}
              {detail.audit_events.length === 0 ? (
                <p className="p-3 text-xs text-muted-foreground">No audit events returned.</p>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}
    </Dialog>
  );
}

function ApprovalDetailDialog({
  approvalId,
  onClose,
  onChanged,
}: {
  approvalId: string;
  onClose: () => void;
  onChanged: () => void;
}) {
  const queryClient = useQueryClient();
  const approvalQuery = useQuery({
    queryKey: ["workforce-approval", approvalId],
    queryFn: () => fetchWorkforceApproval(approvalId),
    retry: false,
  });
  const approval = approvalQuery.data;
  const [payloadText, setPayloadText] = useState("");
  const [note, setNote] = useState("");
  const [reassignTo, setReassignTo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const refresh = () => {
    onChanged();
    void queryClient.invalidateQueries({ queryKey: ["workforce-approval", approvalId] });
    void queryClient.invalidateQueries({ queryKey: ["workforce-approvals"] });
  };
  const editMutation = useMutation({
    mutationFn: () => {
      let payload: Record<string, unknown>;
      try {
        payload = asRecord(JSON.parse(payloadText));
      } catch {
        throw new Error("The action parameters must be a valid JSON object.");
      }
      return editWorkforceApproval(approvalId, { payload, edit_note: note || undefined });
    },
    onSuccess: () => {
      setError(null);
      refresh();
    },
    onError: (mutationError) =>
      setError(mutationError instanceof Error ? mutationError.message : "The edit failed."),
  });
  const revisionMutation = useMutation({
    mutationFn: () =>
      requestWorkforceApprovalRevision(approvalId, note || "Please revise this action."),
    onSuccess: () => {
      setError(null);
      refresh();
    },
    onError: (mutationError) =>
      setError(
        mutationError instanceof Error ? mutationError.message : "The revision request failed.",
      ),
  });
  const reassignMutation = useMutation({
    mutationFn: () => reassignWorkforceApproval(approvalId, reassignTo.trim(), note || undefined),
    onSuccess: () => {
      setError(null);
      refresh();
    },
    onError: (mutationError) =>
      setError(
        mutationError instanceof Error ? mutationError.message : "The reassignment failed.",
      ),
  });
  const decisionMutation = useMutation({
    mutationFn: (status: "approved" | "rejected") =>
      decideWorkforceApproval(approvalId, status, note || undefined),
    onSuccess: () => {
      setError(null);
      refresh();
    },
    onError: (mutationError) =>
      setError(mutationError instanceof Error ? mutationError.message : "The decision failed."),
  });
  const pending = approval?.status === "pending";
  return (
    <Dialog
      open
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      title={approval ? approval.proposed_action : "Approval"}
      description={
        approval
          ? `Version ${approval.version} · ${approval.change_summary ?? "No change summary"}`
          : approvalId
      }
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Close
          </Button>
          {pending ? (
            <>
              <Button
                variant="outline"
                onClick={() => revisionMutation.mutate()}
                disabled={revisionMutation.isPending}
              >
                Request revision
              </Button>
              <Button
                variant="outline"
                onClick={() => decisionMutation.mutate("rejected")}
                disabled={decisionMutation.isPending}
              >
                Reject
              </Button>
              <Button
                onClick={() => decisionMutation.mutate("approved")}
                disabled={decisionMutation.isPending}
              >
                <CheckCircle2 aria-hidden="true" />
                Approve
              </Button>
            </>
          ) : null}
        </>
      }
    >
      {approvalQuery.isLoading ? <LoadingState rows={4} /> : null}
      {approvalQuery.isError ? (
        <ErrorState
          title="Approval unavailable"
          description={
            approvalQuery.error instanceof Error ? approvalQuery.error.message : "The API is unreachable."
          }
        />
      ) : null}
      {approval ? (
        <div className="space-y-5">
          {error ? <ErrorState title="Action failed" description={error} /> : null}
          <div className="flex flex-wrap items-center gap-3">
            <StatusLabel status={approval.status} />
            <span className="font-mono text-[10px] text-muted-foreground">
              hash {approval.parameters_hash?.slice(0, 16) ?? "none"} · task {approval.task_id}
            </span>
          </div>
          <div className="border border-primary/20 bg-primary/5 px-4 py-3">
            <p className="eyebrow text-primary">Human control</p>
            <p className="mt-2 text-xs leading-5 text-muted-foreground">
              The approved action is bound to the version, tool and parameters shown here. Any material
              edit increments the version and invalidates a previous decision. The requester cannot
              decide their own approval.
            </p>
          </div>
          <div>
            <p className="eyebrow text-muted-foreground">Evidence</p>
            <JsonBlock value={approval.evidence_json} />
          </div>
          <div>
            <p className="eyebrow text-muted-foreground">Action parameters</p>
            <textarea
              value={payloadText || JSON.stringify(approval.payload, null, 2)}
              onChange={(event) => setPayloadText(event.target.value)}
              rows={12}
              className="mt-2 w-full border bg-background px-3 py-2 font-mono text-xs"
              disabled={!pending}
            />
            {pending ? (
              <Button
                className="mt-2"
                variant="outline"
                onClick={() => editMutation.mutate()}
                disabled={editMutation.isPending}
              >
                Save material edit
              </Button>
            ) : null}
          </div>
          <label className="block">
            <span className="eyebrow text-muted-foreground">Reviewer note</span>
            <textarea
              value={note}
              onChange={(event) => setNote(event.target.value)}
              rows={2}
              className="mt-2 w-full border bg-background px-3 py-2 text-sm"
            />
          </label>
          {pending ? (
            <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
              <label className="block">
                <span className="eyebrow text-muted-foreground">Reassign reviewer user ID</span>
                <input
                  value={reassignTo}
                  onChange={(event) => setReassignTo(event.target.value)}
                  className="mt-2 h-10 w-full border bg-background px-3 font-mono text-xs"
                />
              </label>
              <Button
                variant="outline"
                onClick={() => reassignMutation.mutate()}
                disabled={!reassignTo.trim() || reassignMutation.isPending}
              >
                Reassign
              </Button>
            </div>
          ) : null}
          {approval.revision_note ? (
            <p className="border bg-muted/30 p-3 text-xs text-muted-foreground">
              Revision requested: {approval.revision_note}
            </p>
          ) : null}
        </div>
      ) : null}
    </Dialog>
  );
}

const agentColumns: DataTableColumn<WorkforceAgent>[] = [
  {
    key: "agent",
    header: "Agent",
    render: (agent) => (
      <div className="flex items-center gap-3">
        <span className="flex size-8 items-center justify-center border bg-muted/40">
          <Bot className="size-4 text-muted-foreground" aria-hidden="true" />
        </span>
        <div>
          <p className="text-sm font-medium">{agent.name}</p>
          <p className="text-[11px] text-muted-foreground">
            {agent.key} · {agent.agent_type}
          </p>
        </div>
      </div>
    ),
  },
  {
    key: "responsibilities",
    header: "Responsibilities",
    render: (agent) => (
      <span className="text-xs text-muted-foreground">
        {agent.responsibilities[0] ?? "No responsibilities"}
      </span>
    ),
  },
  {
    key: "tools",
    header: "Tools",
    render: (agent) => (
      <span className="font-mono text-[10px] text-muted-foreground">
        {agent.allowed_tools.length} allowed · {agent.permission_scope.length} permissions
      </span>
    ),
  },
  {
    key: "work",
    header: "Work",
    render: (agent) => (
      <span className="font-mono text-[10px] text-muted-foreground">
        {agent.active_runs} active · {agent.failed_runs} failed · {agent.run_count} total
      </span>
    ),
  },
  {
    key: "status",
    header: "State",
    render: (agent) => <StatusLabel status={agent.enabled ? "active" : agent.status} />,
  },
];

const runColumns: DataTableColumn<WorkforceRun>[] = [
  {
    key: "run",
    header: "Execution",
    render: (run) => (
      <div>
        <p className="line-clamp-1 text-sm font-medium">{run.goal ?? run.input_text}</p>
        <p className="font-mono text-[10px] text-muted-foreground">
          {run.agent_name ?? run.agent_id} · {formatRelative(run.created_at)}
        </p>
      </div>
    ),
  },
  {
    key: "status",
    header: "Status",
    render: (run) => <StatusLabel status={run.status} />,
  },
  {
    key: "verification",
    header: "Verification",
    render: (run) => (
      <span className="font-mono text-[10px] text-muted-foreground">
        {String(run.verification_json.status ?? "pending")}
      </span>
    ),
  },
  {
    key: "task",
    header: "Assigned work",
    render: (run) => (
      <span className="font-mono text-[10px] text-muted-foreground">{run.task_id ?? "none"}</span>
    ),
  },
];

const approvalColumns: DataTableColumn<WorkforceApproval>[] = [
  {
    key: "action",
    header: "Proposed action",
    render: (approval) => (
      <div>
        <p className="text-sm font-medium">{approval.proposed_action}</p>
        <p className="line-clamp-1 text-[11px] text-muted-foreground">
          {approval.change_summary ?? "No change summary"}
        </p>
      </div>
    ),
  },
  {
    key: "version",
    header: "Version",
    render: (approval) => (
      <span className="font-mono text-[10px] text-muted-foreground">v{approval.version}</span>
    ),
  },
  {
    key: "status",
    header: "Status",
    render: (approval) => <StatusLabel status={approval.status} />,
  },
  {
    key: "created",
    header: "Requested",
    render: (approval) => (
      <span className="font-mono text-[10px] text-muted-foreground">
        {formatRelative(approval.created_at)}
      </span>
    ),
  },
];

export function WorkforcePage() {
  const { openCompanion } = useShell();
  const [tab, setTab] = useState<Tab>("roster");
  const [agentFilter, setAgentFilter] = useState("all");
  const [runFilter, setRunFilter] = useState("all");
  const [approvalFilter, setApprovalFilter] = useState("pending");
  const [selectedAgent, setSelectedAgent] = useState<WorkforceAgent | null>(null);
  const [selectedRun, setSelectedRun] = useState<string | null>(null);
  const [selectedApproval, setSelectedApproval] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [running, setRunning] = useState(false);
  const queryClient = useQueryClient();

  const overviewQuery = useQuery({
    queryKey: ["workforce-overview"],
    queryFn: fetchWorkforceOverview,
    retry: false,
  });
  const agentsQuery = useQuery({
    queryKey: ["workforce-agents"],
    queryFn: fetchWorkforceAgents,
    retry: false,
  });
  const runsQuery = useQuery({
    queryKey: ["workforce-runs", runFilter],
    queryFn: () => fetchWorkforceRuns(runFilter),
    retry: false,
  });
  const approvalsQuery = useQuery({
    queryKey: ["workforce-approvals", approvalFilter],
    queryFn: () => fetchWorkforceApprovals(approvalFilter),
    retry: false,
  });
  const toolsQuery = useQuery({
    queryKey: ["workforce-tools"],
    queryFn: fetchWorkforceTools,
    retry: false,
  });
  const installMutation = useMutation({
    mutationFn: installDefaultAgents,
    onSuccess: () => refresh(),
  });
  const agents = useMemo(() => agentsQuery.data ?? [], [agentsQuery.data]);
  const runs = runsQuery.data ?? [];
  const approvals = approvalsQuery.data ?? [];
  const overview = overviewQuery.data;
  const tools = toolsQuery.data;
  const filteredAgents = useMemo(
    () =>
      agents.filter((agent) =>
        agentFilter === "all"
          ? true
          : agentFilter === "active"
            ? agent.enabled
            : agent.status === agentFilter,
      ),
    [agentFilter, agents],
  );

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: ["workforce-overview"] });
    void queryClient.invalidateQueries({ queryKey: ["workforce-agents"] });
    void queryClient.invalidateQueries({ queryKey: ["workforce-runs"] });
    void queryClient.invalidateQueries({ queryKey: ["workforce-approvals"] });
  }

  const tabs: Array<{ id: Tab; label: string; count?: number }> = [
    { id: "roster", label: "Roster", count: agents.length },
    { id: "runs", label: "Executions", count: runs.length },
    { id: "approvals", label: "Approvals", count: approvals.length },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence / AI Workforce"
        title="AI Workforce"
        description="Configurable agents that understand work, plan bounded steps, use authorized tools, verify results and request human approval for consequential actions."
        meta={
          <>
            <StatusIndicator tone="ai" label="Grounded execution" />
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
              {agents.length} agents · {overview?.running_executions ?? 0} running
            </span>
          </>
        }
        actions={
          <>
            <Button
              variant="outline"
              onClick={() =>
                openCompanion(selectedRun ? `AI Workforce run ${selectedRun.slice(0, 8)}` : "AI Workforce")
              }
            >
              <Sparkles aria-hidden="true" />
              Ask Companion
            </Button>
            {agents.length === 0 ? (
              <Button
                variant="outline"
                onClick={() => installMutation.mutate()}
                disabled={installMutation.isPending}
              >
                <Plus aria-hidden="true" />
                Install default agents
              </Button>
            ) : null}
            <Button
              variant="outline"
              onClick={() => setRunning(true)}
              disabled={agents.length === 0}
            >
              <Play aria-hidden="true" />
              Start execution
            </Button>
            <Button onClick={() => setCreating(true)}>
              <Plus aria-hidden="true" />
              Create agent
            </Button>
          </>
        }
      />

      <MetricStrip
        metrics={[
          {
            label: "Active agents",
            value: String(overview?.active_agents ?? 0),
            detail: "Enabled workforce roles",
            tone: "ai",
          },
          {
            label: "Assigned work",
            value: String(overview?.assigned_work ?? 0),
            detail: "Executions linked to tasks",
            tone: "ok",
          },
          {
            label: "Running",
            value: String(overview?.running_executions ?? 0),
            detail: "AI working or executing",
            tone: "ok",
          },
          {
            label: "Completed",
            value: String(overview?.completed_work ?? 0),
            detail: "Verified results",
            tone: "ok",
          },
          {
            label: "Failed",
            value: String(overview?.failed_work ?? 0),
            detail: "Escalated to employees",
            tone: (overview?.failed_work ?? 0) > 0 ? "warning" : "ok",
          },
          {
            label: "Awaiting approval",
            value: String(overview?.awaiting_approval ?? 0),
            detail: "Human decision required",
            tone: (overview?.awaiting_approval ?? 0) > 0 ? "warning" : "ok",
          },
          {
            label: "Awaiting employee",
            value: String(overview?.awaiting_employee ?? 0),
            detail: "Employee confirmation required",
            tone: (overview?.awaiting_employee ?? 0) > 0 ? "warning" : "ok",
          },
        ]}
      />

      {overviewQuery.isError ? (
        <ErrorState
          title="Workforce unavailable"
          description={
            overviewQuery.error instanceof Error ? overviewQuery.error.message : "The API is unreachable."
          }
        />
      ) : null}

      <div className="flex flex-wrap items-center gap-2 border-b pb-2">
        {tabs.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => setTab(item.id)}
            className={`inline-flex items-center gap-2 border px-3 py-2 font-mono text-[10px] uppercase tracking-[0.12em] transition-colors ${
              tab === item.id
                ? "border-primary bg-primary text-primary-foreground"
                : "bg-card text-muted-foreground hover:bg-muted"
            }`}
          >
            {item.label}
            {typeof item.count === "number" ? <span className="opacity-70">{item.count}</span> : null}
          </button>
        ))}
      </div>

      {tab === "roster" ? (
        <div className="grid gap-6 xl:grid-cols-[1.55fr_1fr]">
          <Panel>
            <div className="border-b px-4 py-4 sm:px-5">
              <SectionHeading
                title="Active agents"
                description="Configurable roles with explicit responsibilities, tools, permissions and limits."
                action={<UsersRound className="size-4 text-muted-foreground" aria-hidden="true" />}
              />
              <FilterBar
                className="mt-4 pb-0"
                onReset={() => setAgentFilter("all")}
                activeCount={agentFilter === "all" ? 0 : 1}
              >
                <FilterSelect
                  value={agentFilter}
                  onChange={setAgentFilter}
                  options={AGENT_FILTERS}
                  label="Filter agents"
                />
              </FilterBar>
            </div>
            <DataTable
              columns={agentColumns}
              rows={filteredAgents}
              getRowKey={(agent) => agent.id}
              onRowClick={setSelectedAgent}
              isLoading={agentsQuery.isLoading}
              error={agentsQuery.isError ? "Agents could not be loaded." : null}
              emptyTitle="No agents configured"
              emptyDescription="Install the default workforce or create a bounded agent."
              emptyAction={
                <Button
                  variant="outline"
                  onClick={() => installMutation.mutate()}
                  disabled={installMutation.isPending}
                >
                  Install default agents
                </Button>
              }
            />
          </Panel>

          <div className="space-y-6">
            <Panel>
              <div className="border-b px-4 py-4">
                <SectionHeading
                  title="Recent executions"
                  description="Every run records understanding, plan, tool calls and verification."
                  action={<ClipboardCheck className="size-4 text-muted-foreground" aria-hidden="true" />}
                />
              </div>
              <div className="divide-y">
                {(overview?.recent_runs ?? []).map((run) => (
                  <button
                    key={run.id}
                    type="button"
                    onClick={() => setSelectedRun(run.id)}
                    className="block w-full px-4 py-3 text-left transition-colors hover:bg-muted/40"
                  >
                    <div className="flex items-center justify-between gap-3">
                      <StatusLabel status={run.status} />
                      <span className="font-mono text-[9px] text-muted-foreground">
                        {formatRelative(run.created_at)}
                      </span>
                    </div>
                    <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">
                      {run.goal ?? run.output_text ?? run.error_message ?? run.input_text}
                    </p>
                  </button>
                ))}
                {!overview?.recent_runs.length && !overviewQuery.isLoading ? (
                  <EmptyState title="No executions yet" description="Start an agent to create a verified run." />
                ) : null}
              </div>
            </Panel>

            <Panel>
              <div className="border-b px-4 py-4">
                <SectionHeading
                  title="Tool boundaries"
                  description="Closed registry enforced by the backend."
                  action={<ShieldCheck className="size-4 text-muted-foreground" aria-hidden="true" />}
                />
              </div>
              <div className="space-y-3 px-4 py-4">
                {toolsQuery.isLoading ? <LoadingState rows={3} /> : null}
                {tools ? (
                  <>
                    <p className="text-xs leading-5 text-muted-foreground">
                      {tools.tools.filter((tool) => tool.consequential).length} consequential tools
                      require approval. {tools.tools.filter((tool) => tool.implemented).length} tools
                      have live adapters.
                    </p>
                    <div className="flex flex-wrap gap-1">
                      {tools.always_denied.map((tool) => (
                        <span
                          key={tool}
                          className="border border-destructive/30 bg-destructive/5 px-2 py-1 font-mono text-[9px] text-destructive"
                        >
                          {tool}
                        </span>
                      ))}
                    </div>
                    <ul className="space-y-2 text-xs leading-5 text-muted-foreground">
                      <li>Tenant scope comes only from the verified session.</li>
                      <li>Agents cannot access raw SQL, shell, credentials or PLC/SCADA writes.</li>
                      <li>Writes are read back from the authoritative table before verification.</li>
                      <li>Approvals bind the exact action, version and parameters hash.</li>
                    </ul>
                  </>
                ) : null}
              </div>
            </Panel>
          </div>
        </div>
      ) : null}

      {tab === "runs" ? (
        <Panel>
          <div className="border-b px-4 py-4 sm:px-5">
            <SectionHeading
              title="Execution history"
              description="Completed, failed and in-progress workforce work."
              action={<GitBranch className="size-4 text-muted-foreground" aria-hidden="true" />}
            />
            <FilterBar
              className="mt-4 pb-0"
              onReset={() => setRunFilter("all")}
              activeCount={runFilter === "all" ? 0 : 1}
            >
              <FilterSelect
                value={runFilter}
                onChange={setRunFilter}
                options={RUN_FILTERS}
                label="Filter executions"
              />
            </FilterBar>
          </div>
          <DataTable
            columns={runColumns}
            rows={runs}
            getRowKey={(run) => run.id}
            onRowClick={(run) => setSelectedRun(run.id)}
            isLoading={runsQuery.isLoading}
            error={runsQuery.isError ? "Executions could not be loaded." : null}
            emptyTitle="No executions"
            emptyDescription="Start an agent or change the filter."
          />
        </Panel>
      ) : null}

      {tab === "approvals" ? (
        <div className="grid gap-6 xl:grid-cols-[1.45fr_1fr]">
          <Panel>
            <div className="border-b px-4 py-4 sm:px-5">
              <SectionHeading
                title="Approvals"
                description="Review evidence, edit the proposed action, request a revision, reassign or decide."
                action={<ShieldCheck className="size-4 text-muted-foreground" aria-hidden="true" />}
              />
              <FilterBar
                className="mt-4 pb-0"
                onReset={() => setApprovalFilter("pending")}
                activeCount={approvalFilter === "pending" ? 0 : 1}
              >
                <FilterSelect
                  value={approvalFilter}
                  onChange={setApprovalFilter}
                  options={APPROVAL_FILTERS}
                  label="Filter approvals"
                />
              </FilterBar>
            </div>
            <DataTable
              columns={approvalColumns}
              rows={approvals}
              getRowKey={(approval) => approval.id}
              onRowClick={(approval) => setSelectedApproval(approval.id)}
              isLoading={approvalsQuery.isLoading}
              error={approvalsQuery.isError ? "Approvals could not be loaded." : null}
              emptyTitle="No approvals"
              emptyDescription="Consequential agent actions appear here before execution."
            />
          </Panel>
          <Panel>
            <div className="border-b px-4 py-4">
              <SectionHeading
                title="Human control"
                description="A decision never covers a changed action."
                action={<TriangleAlert className="size-4 text-muted-foreground" aria-hidden="true" />}
              />
            </div>
            <ul className="space-y-3 px-4 py-4 text-xs leading-5 text-muted-foreground">
              <li>Inspect the evidence and the exact parameters before deciding.</li>
              <li>Editing material parameters increments the version and invalidates the prior decision.</li>
              <li>Requesting a revision sends the action back to the requester.</li>
              <li>Reassignment keeps separation of duties: the requester can never approve their own action.</li>
              <li>Rejected actions are recorded and never executed.</li>
            </ul>
          </Panel>
        </div>
      ) : null}

      {creating ? <CreateAgentDialog onClose={() => setCreating(false)} onSaved={refresh} /> : null}
      {running ? <RunDialog agents={agents} onClose={() => setRunning(false)} onSaved={refresh} /> : null}
      {selectedAgent ? (
        <AgentDetailDialog
          agent={selectedAgent}
          onClose={() => setSelectedAgent(null)}
          onRun={() => {
            setRunning(true);
          }}
          onSaved={refresh}
        />
      ) : null}
      {selectedRun ? (
        <RunDetailDialog
          runId={selectedRun}
          onClose={() => setSelectedRun(null)}
          onChanged={refresh}
        />
      ) : null}
      {selectedApproval ? (
        <ApprovalDetailDialog
          approvalId={selectedApproval}
          onClose={() => setSelectedApproval(null)}
          onChanged={refresh}
        />
      ) : null}
    </div>
  );
}
