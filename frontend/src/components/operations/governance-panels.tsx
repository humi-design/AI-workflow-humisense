import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, BellRing, Check, Play, Plus, ShieldCheck } from "lucide-react";
import { useState } from "react";

import { EmptyState, ErrorState, LoadingState } from "@/components/shell/states";
import { Button } from "@/components/ui/button";
import {
  acknowledgeAlert,
  createAlertRule,
  executeRetention,
  fetchAlertEvents,
  fetchAlertRules,
  fetchRetentionPolicies,
  upsertRetentionPolicy,
} from "@/lib/api/ai";
import { formatRelative } from "@/lib/format";

const DATA_CLASSES = [
  "industrial_telemetry",
  "raw_connector_payloads",
  "normalized_readings",
  "audit_events",
  "documents",
  "temporary_attachments",
  "webhook_events",
  "agent_execution_logs",
  "synchronization_history",
  "llm_usage",
];

export function RetentionPanel() {
  const queryClient = useQueryClient();
  const policiesQuery = useQuery({ queryKey: ["retention-policies"], queryFn: fetchRetentionPolicies, retry: false });
  const [dataClass, setDataClass] = useState("industrial_telemetry");
  const [days, setDays] = useState(90);
  const [error, setError] = useState<string | null>(null);
  const [lastRun, setLastRun] = useState<string | null>(null);
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["retention-policies"] });
  const saveMutation = useMutation({
    mutationFn: () => upsertRetentionPolicy({ data_class: dataClass, retention_days: days, enabled: true }),
    onSuccess: () => { setError(null); refresh(); },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Policy could not be saved."),
  });
  const runMutation = useMutation({
    mutationFn: () => executeRetention(dataClass, true),
    onSuccess: (run) => { setLastRun(`${run.mode}: ${run.deleted_count} record(s) matched the ${run.data_class} cutoff.`); setError(null); },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Retention run failed."),
  });

  return (
    <div className="space-y-6">
      {error ? <ErrorState title="Retention action failed" description={error} /> : null}
      <div className="border bg-card">
        <div className="border-b px-4 py-4 sm:px-5"><h2 className="font-display text-base font-semibold">Retention policies</h2><p className="mt-1 text-xs text-muted-foreground">Audit events are protected by a minimum 365-day floor. Legal hold always wins.</p></div>
        <div className="grid gap-4 px-4 py-5 sm:grid-cols-[1fr_8rem_auto] sm:px-5">
          <label className="block"><span className="eyebrow text-muted-foreground">Data class</span><select value={dataClass} onChange={(event) => setDataClass(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm">{DATA_CLASSES.map((item) => <option key={item}>{item}</option>)}</select></label>
          <label className="block"><span className="eyebrow text-muted-foreground">Days</span><input type="number" min={1} value={days} onChange={(event) => setDays(Number(event.target.value))} className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
          <div className="flex items-end gap-2"><Button onClick={() => saveMutation.mutate()} disabled={saveMutation.isPending}><Plus aria-hidden="true" />Save policy</Button><Button variant="outline" onClick={() => runMutation.mutate()} disabled={runMutation.isPending}><Play aria-hidden="true" />Dry run</Button></div>
        </div>
        {lastRun ? <p className="border-t px-4 py-3 text-xs text-muted-foreground sm:px-5">{lastRun}</p> : null}
        <div className="divide-y border-t">
          {policiesQuery.isLoading ? <div className="p-4"><LoadingState rows={3} /></div> : null}
          {policiesQuery.data?.map((policy) => (
            <div key={policy.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-5">
              <div><p className="text-sm font-medium">{policy.data_class}</p><p className="mt-1 text-[11px] text-muted-foreground">{policy.retention_days} days · {policy.enabled ? "enabled" : "disabled"}{policy.legal_hold ? " · legal hold" : ""}</p></div>
              <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">{formatRelative(policy.updated_at)}</span>
            </div>
          ))}
          {policiesQuery.data?.length === 0 ? <EmptyState title="No retention policies" description="Create a policy for each data class you store." icon={Archive} /> : null}
        </div>
      </div>
    </div>
  );
}

export function AlertsPanel() {
  const queryClient = useQueryClient();
  const rulesQuery = useQuery({ queryKey: ["alert-rules"], queryFn: fetchAlertRules, retry: false });
  const eventsQuery = useQuery({ queryKey: ["alert-events"], queryFn: fetchAlertEvents, retry: false });
  const [condition, setCondition] = useState("connector_failures");
  const [threshold, setThreshold] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["alert-rules"] });
    void queryClient.invalidateQueries({ queryKey: ["alert-events"] });
  };
  const createMutation = useMutation({
    mutationFn: () => createAlertRule({
      key: `${condition}-${Date.now()}`,
      name: condition.replaceAll("_", " "),
      condition_type: condition,
      threshold,
      window_minutes: 60,
      severity: "warning",
      channel: "email",
      recipients: [],
      enabled: true,
    }),
    onSuccess: () => { setError(null); refresh(); },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Alert rule could not be created."),
  });
  const ackMutation = useMutation({
    mutationFn: (id: string) => acknowledgeAlert(id),
    onSuccess: refresh,
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Alert could not be acknowledged."),
  });

  return (
    <div className="space-y-6">
      {error ? <ErrorState title="Alert action failed" description={error} /> : null}
      <div className="border bg-card">
        <div className="border-b px-4 py-4 sm:px-5"><h2 className="font-display text-base font-semibold">Alert rules</h2><p className="mt-1 text-xs text-muted-foreground">Rules run from the scheduled alert-evaluate task and on demand.</p></div>
        <div className="flex flex-wrap items-end gap-3 px-4 py-5 sm:px-5">
          <label className="block min-w-56"><span className="eyebrow text-muted-foreground">Condition</span><select value={condition} onChange={(event) => setCondition(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm">{["connector_failures", "stale_connector_sync", "ml_anomalies", "agent_failures", "open_anomalies", "task_backlog", "stale_scheduled_jobs"].map((item) => <option key={item}>{item}</option>)}</select></label>
          <label className="block w-28"><span className="eyebrow text-muted-foreground">Threshold</span><input type="number" min={1} value={threshold} onChange={(event) => setThreshold(Number(event.target.value))} className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
          <Button onClick={() => createMutation.mutate()} disabled={createMutation.isPending}><BellRing aria-hidden="true" />Add rule</Button>
        </div>
        <div className="divide-y border-t">
          {rulesQuery.data?.map((rule) => (
            <div key={rule.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-5">
              <div><p className="text-sm font-medium">{rule.name}</p><p className="mt-1 font-mono text-[10px] text-muted-foreground">{rule.condition_type} · threshold {rule.threshold ?? "n/a"} · {rule.window_minutes}m window</p></div>
              <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">{rule.enabled ? "enabled" : "disabled"}</span>
            </div>
          ))}
          {rulesQuery.data?.length === 0 ? <EmptyState title="No alert rules" description="Add a rule to watch connector, agent, ML or task health." icon={ShieldCheck} /> : null}
        </div>
      </div>

      <div className="border bg-card">
        <div className="border-b px-4 py-4 sm:px-5"><h2 className="font-display text-base font-semibold">Alert events</h2></div>
        <div className="divide-y">
          {eventsQuery.data?.map((event) => (
            <div key={event.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-5">
              <div><p className="text-sm font-medium">{event.title}</p><p className="mt-1 text-[11px] text-muted-foreground">{event.body} · {formatRelative(event.triggered_at)}</p></div>
              {event.status === "open" ? <Button size="sm" variant="outline" onClick={() => ackMutation.mutate(event.id)} disabled={ackMutation.isPending}><Check aria-hidden="true" />Acknowledge</Button> : <span className="font-mono text-[9px] uppercase text-muted-foreground">{event.status}</span>}
            </div>
          ))}
          {eventsQuery.data?.length === 0 ? <EmptyState title="No alerts" description="Triggered alerts will appear here." icon={BellRing} /> : null}
        </div>
      </div>
    </div>
  );
}
