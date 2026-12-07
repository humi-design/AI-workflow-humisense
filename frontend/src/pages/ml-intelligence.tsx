import {
  Activity,
  ArrowUpRight,
  BrainCircuit,
  CircleAlert,
  Cpu,
  Gauge,
  LineChart,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Dialog } from "@/components/shell/dialog";
import { FilterSelect } from "@/components/shell/filter-bar";
import { PageHeader } from "@/components/shell/page-header";
import {
  KeyValue,
  MetricStrip,
  Panel,
  SectionHeading,
  StatusLabel,
} from "@/components/shell/presentation";
import { SourceBadge, SourceNote } from "@/components/shell/source-badge";
import { StatusIndicator } from "@/components/shell/status-indicator";
import { EmptyState, ErrorState, LoadingState } from "@/components/shell/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  acknowledgeMlFinding,
  assessMlData,
  fetchMlFindings,
  fetchMlModels,
  fetchMlOverview,
  promoteMlVersion,
  resolveMlFinding,
  rollbackMlVersion,
  runMlAnomaly,
  runMlForecast,
  runMlProduction,
  submitMlFeedback,
  trainMlVersion,
  type MlAssessment,
  type MlFinding,
  type MlForecastResult,
  type MlModel,
} from "@/lib/api/ai";
import { getAccessToken } from "@/lib/api/session";
import { useProduction } from "@/lib/hooks/use-workspace-data";
import { formatDate, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

const STATUS_OPTIONS = [
  { value: "open", label: "Open findings" },
  { value: "acknowledged", label: "Acknowledged" },
  { value: "resolved", label: "Resolved" },
  { value: "", label: "All findings" },
];

const SEVERITY_OPTIONS = [
  { value: "", label: "All severities" },
  { value: "critical", label: "Critical" },
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

const METHOD_OPTIONS = [
  { value: "robust_zscore", label: "Robust z-score" },
  { value: "ewma", label: "EWMA control chart" },
  { value: "isolation_forest", label: "Isolation Forest" },
];

const TRAIN_TYPES = [
  { value: "robust_zscore", label: "Robust z-score baseline" },
  { value: "ewma", label: "EWMA baseline" },
  { value: "isolation_forest", label: "Isolation Forest" },
  { value: "seasonal_naive", label: "Seasonal naive forecast" },
  { value: "production_forecast", label: "Production forecast" },
];

function severityTone(severity: string): "destructive" | "warning" | "secondary" | "outline" {
  if (severity === "critical" || severity === "high") return "destructive";
  if (severity === "medium") return "warning";
  if (severity === "low") return "secondary";
  return "outline";
}

function SeverityIcon({ severity }: { severity: string }) {
  if (severity === "critical" || severity === "high") {
    return <TriangleAlert className="size-3" aria-hidden="true" />;
  }
  return <CircleAlert className="size-3" aria-hidden="true" />;
}

function FindingDialog({
  finding,
  onClose,
  onFeedback,
  onAcknowledge,
  onResolve,
  busy,
}: {
  finding: MlFinding | null;
  onClose: () => void;
  onFeedback: (value: "useful" | "false_alarm" | "already_known" | "requires_investigation") => void;
  onAcknowledge: () => void;
  onResolve: () => void;
  busy: boolean;
}) {
  if (!finding) return null;
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={`${finding.finding_type.replaceAll("_", " ")} · ${finding.sensor_name ?? "sensor"}`}
      description={`${finding.severity} severity · ${formatDate(finding.detected_at)}`}
      size="lg"
      footer={
        <>
          <Button variant="outline" onClick={() => onFeedback("false_alarm")} disabled={busy}>
            False alarm
          </Button>
          <Button variant="outline" onClick={() => onFeedback("useful")} disabled={busy}>
            Useful
          </Button>
          <Button variant="outline" onClick={onAcknowledge} disabled={busy || finding.status !== "open"}>
            Acknowledge
          </Button>
          <Button onClick={onResolve} disabled={busy || finding.status === "resolved"}>
            Resolve
          </Button>
        </>
      }
    >
      <div className="flex flex-wrap items-center gap-3 border-b pb-4">
        <Badge variant={severityTone(finding.severity)} className="rounded-sm font-mono uppercase tracking-[0.1em]">
          <SeverityIcon severity={finding.severity} />
          {finding.severity}
        </Badge>
        <StatusLabel status={finding.status} />
        {finding.synthetic ? <Badge variant="warning">Synthetic data</Badge> : null}
        <span className="ml-auto font-mono text-[10px] text-muted-foreground">
          {finding.model_name ?? "statistical baseline"}
          {finding.model_version ? ` · v${finding.model_version}` : ""}
        </span>
      </div>
      <div className="mt-5 grid gap-5 sm:grid-cols-2">
        <dl className="grid grid-cols-2 gap-4">
          <KeyValue label="Score">{finding.score === null ? "n/a" : finding.score.toFixed(2)}</KeyValue>
          <KeyValue label="Detected">{formatRelative(finding.detected_at)}</KeyValue>
          <KeyValue label="Machine">{finding.machine_id ? finding.machine_id.slice(0, 8) : "Unscoped"}</KeyValue>
          <KeyValue label="Tag">{finding.tag_id ?? "n/a"}</KeyValue>
        </dl>
        <div className="border bg-muted/20 p-4">
          <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted-foreground">Confidence</p>
          <p className="mt-2 text-sm leading-6">{finding.confidence_note}</p>
        </div>
      </div>
      <div className="mt-5 border border-warning/30 bg-warning/5 p-4">
        <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-warning-foreground dark:text-warning">
          Limitations
        </p>
        <p className="mt-2 text-sm leading-6">{finding.limitations}</p>
      </div>
      <details className="mt-5 border">
        <summary className="cursor-pointer px-4 py-3 font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
          Evidence and provenance
        </summary>
        <pre className="max-h-64 overflow-auto border-t bg-muted/30 p-4 text-xs leading-5">
          {JSON.stringify(finding.evidence, null, 2)}
        </pre>
      </details>
    </Dialog>
  );
}

function ModelRow({
  model,
  onPromote,
  onRollback,
  busy,
}: {
  model: MlModel;
  onPromote: (model: MlModel) => void;
  onRollback: (model: MlModel) => void;
  busy: boolean;
}) {
  const status = model.deployment_status ?? model.status;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border/60 px-4 py-3 first:border-t-0 sm:px-5">
      <div className="min-w-0">
        <p className="truncate text-sm font-medium">{model.name}</p>
        <p className="mt-1 font-mono text-[10px] text-muted-foreground">
          {model.model_type} · v{model.version} · {model.training_row_count ?? 0} rows
          {model.data_is_synthetic ? " · SYNTHETIC" : ""}
        </p>
      </div>
      <div className="flex items-center gap-2">
        <StatusLabel status={status} />
        {status === "trained" || status === "shadow" ? (
          <Button size="sm" variant="outline" onClick={() => onPromote(model)} disabled={busy}>
            Activate
          </Button>
        ) : null}
        {status === "retired" ? (
          <Button size="sm" variant="outline" onClick={() => onRollback(model)} disabled={busy}>
            Rollback
          </Button>
        ) : null}
      </div>
    </div>
  );
}

export function MlIntelligencePage() {
  const queryClient = useQueryClient();
  const token = getAccessToken();
  const production = useProduction();
  const machines = useMemo(
    () => production.data.lines.flatMap((line) => line.machines),
    [production.data.lines],
  );
  const [machineId, setMachineId] = useState("");
  const [statusFilter, setStatusFilter] = useState("open");
  const [severityFilter, setSeverityFilter] = useState("");
  const [method, setMethod] = useState("robust_zscore");
  const [selectedFinding, setSelectedFinding] = useState<MlFinding | null>(null);
  const [assessment, setAssessment] = useState<MlAssessment | null>(null);
  const [forecast, setForecast] = useState<MlForecastResult | null>(null);
  const [productionResult, setProductionResult] = useState<Record<string, unknown> | null>(null);
  const [modelName, setModelName] = useState("vibration-anomaly");
  const [modelType, setModelType] = useState("robust_zscore");
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!machineId && machines.length > 0) {
      setMachineId(machines[0].id);
    }
  }, [machineId, machines]);

  const overviewQuery = useQuery({
    queryKey: ["ml-overview", token],
    queryFn: fetchMlOverview,
    enabled: Boolean(token),
    retry: false,
  });
  const findingsQuery = useQuery({
    queryKey: ["ml-findings", token, machineId, statusFilter, severityFilter],
    queryFn: () =>
      fetchMlFindings({
        machine_id: machineId || undefined,
        status: statusFilter || undefined,
        severity: severityFilter || undefined,
        limit: 100,
      }),
    enabled: Boolean(token),
    retry: false,
  });
  const modelsQuery = useQuery({
    queryKey: ["ml-models", token],
    queryFn: fetchMlModels,
    enabled: Boolean(token),
    retry: false,
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["ml-overview"] });
    void queryClient.invalidateQueries({ queryKey: ["ml-findings"] });
    void queryClient.invalidateQueries({ queryKey: ["ml-models"] });
  };

  const assessMutation = useMutation({
    mutationFn: () =>
      assessMlData({
        machine_id: machineId || undefined,
        objective: "anomaly",
      }),
    onSuccess: (result) => {
      setAssessment(result);
      setNotice(null);
      refresh();
    },
    onError: (error: Error) => setNotice(error.message),
  });

  const anomalyMutation = useMutation({
    mutationFn: () =>
      runMlAnomaly({
        machine_id: machineId || undefined,
        method,
      }),
    onSuccess: () => {
      setNotice("Anomaly inference completed. Findings were evaluated and logged.");
      refresh();
    },
    onError: (error: Error) => setNotice(error.message),
  });

  const forecastMutation = useMutation({
    mutationFn: () => runMlForecast({ machine_id: machineId || undefined, horizon: 24 }),
    onSuccess: (result) => {
      setForecast(result);
      setNotice(null);
      refresh();
    },
    onError: (error: Error) => setNotice(error.message),
  });

  const productionMutation = useMutation({
    mutationFn: () => runMlProduction({ machine_id: machineId || undefined }),
    onSuccess: (result) => {
      setProductionResult(result);
      setNotice(null);
    },
    onError: (error: Error) => setNotice(error.message),
  });

  const trainMutation = useMutation({
    mutationFn: () =>
      trainMlVersion(modelName, {
        model_type: modelType,
        machine_id: machineId || undefined,
        window_days: 7,
      }),
    onSuccess: (job) => {
      setNotice(`Training queued (${job.job_id.slice(0, 8)}). The ml-training cron task executes queued jobs.`);
      refresh();
    },
    onError: (error: Error) => setNotice(error.message),
  });

  const promoteMutation = useMutation({
    mutationFn: (model: MlModel) => promoteMlVersion(model.name, model.version, "active"),
    onSuccess: () => {
      setNotice("Model version activated. Previous active version was retired.");
      refresh();
    },
    onError: (error: Error) => setNotice(error.message),
  });

  const rollbackMutation = useMutation({
    mutationFn: (model: MlModel) => rollbackMlVersion(model.name, model.version),
    onSuccess: () => {
      setNotice("Model rolled back.");
      refresh();
    },
    onError: (error: Error) => setNotice(error.message),
  });

  const feedbackMutation = useMutation({
    mutationFn: (value: "useful" | "false_alarm" | "already_known" | "requires_investigation") =>
      selectedFinding ? submitMlFeedback(selectedFinding.id, value) : Promise.resolve({}),
    onSuccess: () => {
      setNotice("Feedback recorded. It informs review, not automatic model changes.");
      refresh();
    },
    onError: (error: Error) => setNotice(error.message),
  });

  const acknowledgeMutation = useMutation({
    mutationFn: () => (selectedFinding ? acknowledgeMlFinding(selectedFinding.id) : Promise.reject(new Error("No finding selected."))),
    onSuccess: (finding) => {
      setSelectedFinding(finding);
      refresh();
    },
    onError: (error: Error) => setNotice(error.message),
  });

  const resolveMutation = useMutation({
    mutationFn: () => (selectedFinding ? resolveMlFinding(selectedFinding.id) : Promise.reject(new Error("No finding selected."))),
    onSuccess: (finding) => {
      setSelectedFinding(finding);
      refresh();
    },
    onError: (error: Error) => setNotice(error.message),
  });

  const findings = findingsQuery.data?.items ?? [];
  const models = modelsQuery.data ?? [];
  const busy =
    assessMutation.isPending ||
    anomalyMutation.isPending ||
    forecastMutation.isPending ||
    productionMutation.isPending ||
    trainMutation.isPending ||
    promoteMutation.isPending ||
    rollbackMutation.isPending ||
    feedbackMutation.isPending ||
    acknowledgeMutation.isPending ||
    resolveMutation.isPending;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence / ML Engine"
        title="Industrial ML intelligence"
        description="Assess whether the data supports an analytical method, run bounded anomaly and forecast analysis, and review every finding with its evidence and limitations. The engine is advisory only."
        meta={
          <>
            <SourceBadge source={production.source} />
            <SourceNote source={production.source} />
            <StatusIndicator tone="ai" label="Advisory, not autonomous control" />
            {overviewQuery.data?.synthetic_data_visible ? (
              <Badge variant="warning" className="rounded-sm font-mono text-[9px] uppercase tracking-[0.12em]">
                Synthetic data can appear below
              </Badge>
            ) : null}
          </>
        }
        actions={
          <>
            <Button variant="outline" onClick={() => assessMutation.mutate()} disabled={busy || !machineId}>
              <Gauge aria-hidden="true" />
              Assess data
            </Button>
            <Button onClick={() => anomalyMutation.mutate()} disabled={busy || !machineId}>
              <Sparkles aria-hidden="true" />
              Run anomaly scan
            </Button>
          </>
        }
      />

      <MetricStrip
        metrics={[
          {
            label: "Machines assessed",
            value: String(overviewQuery.data?.machines_assessed ?? 0),
            detail: "Distinct machines with quality reports",
            tone: "info",
          },
          {
            label: "Sensors analyzed",
            value: String(overviewQuery.data?.sensors_analyzed ?? 0),
            detail: "Tenant-scoped numeric tags",
            tone: "ok",
          },
          {
            label: "Active models",
            value: String(overviewQuery.data?.active_models ?? 0),
            detail: "Checksum-verified registry entries",
            tone: "ai",
          },
          {
            label: "Open findings",
            value: String(overviewQuery.data?.open_findings ?? 0),
            detail: `${overviewQuery.data?.high_severity_findings ?? 0} high or critical`,
            tone: (overviewQuery.data?.high_severity_findings ?? 0) > 0 ? "critical" : "ok",
          },
        ]}
      />

      {notice ? (
        <div className="flex items-start gap-3 border border-primary/25 bg-primary/5 px-4 py-3 text-sm">
          <BrainCircuit className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
          <p>{notice}</p>
        </div>
      ) : null}

      {overviewQuery.isError ? (
        <ErrorState
          title="ML overview is unavailable"
          description={overviewQuery.error instanceof Error ? overviewQuery.error.message : "The ML API did not respond."}
          onRetry={() => void overviewQuery.refetch()}
        />
      ) : null}

      <div className="grid gap-6 xl:grid-cols-[1.15fr_0.85fr]">
        <Panel>
          <div className="border-b px-4 py-4 sm:px-5">
            <SectionHeading
              title="Analysis scope"
              description="Pick one machine. The backend resolves its tenant-scoped numeric tags; no client-supplied tenant ID is trusted."
              action={<Cpu className="size-4 text-muted-foreground" aria-hidden="true" />}
            />
            <div className="mt-4 flex flex-wrap gap-2">
              <FilterSelect
                value={machineId}
                onChange={setMachineId}
                options={[
                  { value: "", label: "Select a machine" },
                  ...machines.map((machine) => ({ value: machine.id, label: `${machine.name} · ${machine.code}` })),
                ]}
                label="Machine"
              />
              <FilterSelect value={method} onChange={setMethod} options={METHOD_OPTIONS} label="Anomaly method" />
            </div>
          </div>
          {!machines.length ? (
            <EmptyState
              title="No machines available"
              description="Connect a historian or seed the synthetic development dataset before running ML analysis."
              icon={FactoryIcon}
            />
          ) : (
            <div className="space-y-4 p-4 sm:p-5">
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" size="sm" onClick={() => forecastMutation.mutate()} disabled={busy || !machineId}>
                  <LineChart aria-hidden="true" />
                  Forecast 24 steps
                </Button>
                <Button variant="outline" size="sm" onClick={() => productionMutation.mutate()} disabled={busy || !machineId}>
                  <Activity aria-hidden="true" />
                  Production trend
                </Button>
              </div>
              {assessment ? (
                <div className="border bg-muted/20 p-4">
                  <div className="flex items-center justify-between gap-3">
                    <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted-foreground">
                      Latest assessment
                    </p>
                    <StatusLabel status={assessment.status} />
                  </div>
                  <div className="mt-3 space-y-2">
                    {assessment.datasets.map((dataset) => (
                      <div key={dataset.tag_id} className="border bg-card px-3 py-2 text-sm">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-medium">{dataset.sensor_name}</span>
                          <span className="font-mono text-[10px] text-muted-foreground">
                            {String(dataset.assessment.profile.observation_count ?? 0)} rows · {dataset.assessment.status}
                          </span>
                        </div>
                        {dataset.assessment.reasons.length ? (
                          <p className="mt-1 text-xs leading-5 text-muted-foreground">{dataset.assessment.reasons.join(" ")}</p>
                        ) : null}
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <p className="border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">
                  Run an assessment to see observation counts, missing data and method suitability.
                </p>
              )}
              {forecast ? (
                <div className="border bg-muted/20 p-4">
                  <div className="flex items-center justify-between gap-3">
                    <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted-foreground">
                      Forecast · {forecast.method ?? "seasonal naive"}
                    </p>
                    <StatusLabel status={forecast.status} />
                  </div>
                  <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
                    {forecast.forecast.slice(0, 4).map((point) => (
                      <div key={point.timestamp} className="border bg-card px-3 py-2">
                        <p className="font-mono text-[9px] text-muted-foreground">{formatDate(point.timestamp)}</p>
                        <p className="mt-1 text-sm font-medium">{point.value.toFixed(2)}</p>
                      </div>
                    ))}
                  </div>
                  {forecast.evaluation ? (
                    <p className="mt-3 text-xs text-muted-foreground">
                      Chronological backtest · MAE {Number(forecast.evaluation.metrics.mae ?? 0).toFixed(2)} · baseline{" "}
                      {Number(forecast.evaluation.baseline_metrics.mae ?? 0).toFixed(2)}
                    </p>
                  ) : null}
                </div>
              ) : null}
              {productionResult ? (
                <div className="border bg-muted/20 p-4">
                  <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted-foreground">
                    Production trend
                  </p>
                  <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <KeyValue label="Produced">{String(productionResult.units_produced_total ?? "n/a")}</KeyValue>
                    <KeyValue label="Rejected">{String(productionResult.units_rejected_total ?? "n/a")}</KeyValue>
                    <KeyValue label="Rejection">{String(productionResult.rejection_rate ?? "n/a")}</KeyValue>
                    <KeyValue label="Trend">{String(productionResult.trend ?? "n/a")}</KeyValue>
                  </div>
                </div>
              ) : null}
            </div>
          )}
        </Panel>

        <Panel>
          <div className="border-b px-4 py-4 sm:px-5">
            <SectionHeading
              title="Findings"
              description="Structured observations with evidence, confidence notes and limitations."
              action={<ShieldCheck className="size-4 text-muted-foreground" aria-hidden="true" />}
            />
            <div className="mt-4 flex flex-wrap gap-2">
              <FilterSelect value={statusFilter} onChange={setStatusFilter} options={STATUS_OPTIONS} label="Finding status" />
              <FilterSelect value={severityFilter} onChange={setSeverityFilter} options={SEVERITY_OPTIONS} label="Severity" />
            </div>
          </div>
          {findingsQuery.isLoading ? (
            <LoadingState label="Loading findings" className="p-5" />
          ) : findingsQuery.isError ? (
            <ErrorState
              className="m-4"
              title="Findings are unavailable"
              description={findingsQuery.error instanceof Error ? findingsQuery.error.message : "The ML API did not respond."}
              onRetry={() => void findingsQuery.refetch()}
            />
          ) : findings.length === 0 ? (
            <EmptyState
              title="No findings in this view"
              description="Run an anomaly scan or widen the filters. A clean scan does not prove the asset is healthy."
              icon={ShieldCheck}
            />
          ) : (
            <div className="divide-y">
              {findings.map((finding) => (
                <button
                  key={finding.id}
                  type="button"
                  onClick={() => setSelectedFinding(finding)}
                  className="flex w-full items-start justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-muted/40 sm:px-5"
                >
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant={severityTone(finding.severity)} className="rounded-sm font-mono text-[9px] uppercase tracking-[0.1em]">
                        {finding.severity}
                      </Badge>
                      <span className="text-sm font-medium capitalize">{finding.finding_type.replaceAll("_", " ")}</span>
                      {finding.synthetic ? <Badge variant="warning">SYNTHETIC</Badge> : null}
                    </div>
                    <p className="mt-1 truncate text-xs text-muted-foreground">
                      {finding.sensor_name ?? "sensor"} · {finding.machine_id ? finding.machine_id.slice(0, 8) : "unscoped"} ·{" "}
                      {formatRelative(finding.detected_at)}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <StatusLabel status={finding.status} />
                    <ArrowUpRight className="size-3.5 text-muted-foreground" aria-hidden="true" />
                  </div>
                </button>
              ))}
            </div>
          )}
          <div className="border-t px-4 py-3 text-xs text-muted-foreground sm:px-5">
            {findingsQuery.data?.total ?? 0} total · {overviewQuery.data?.suppressed_findings ?? 0} suppressed by cooldown
          </div>
        </Panel>
      </div>

      <Panel>
        <div className="border-b px-4 py-4 sm:px-5">
          <SectionHeading
            title="Model registry"
            description="Train a bounded version, activate it, or roll back to a previously validated version. Training runs in the cron worker, not inside the HTTP request."
            action={<Cpu className="size-4 text-muted-foreground" aria-hidden="true" />}
          />
          <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:items-end">
            <label className="flex flex-col gap-1">
              <span className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Model name</span>
              <input
                value={modelName}
                onChange={(event) => setModelName(event.target.value)}
                className="h-9 border bg-card px-3 text-sm outline-none focus:border-primary"
                placeholder="vibration-anomaly"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">Training method</span>
              <select
                value={modelType}
                onChange={(event) => setModelType(event.target.value)}
                className="h-9 border bg-card px-3 text-sm outline-none focus:border-primary"
              >
                {TRAIN_TYPES.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>
            <Button onClick={() => trainMutation.mutate()} disabled={busy || !machineId || !modelName.trim()}>
              Queue training
            </Button>
          </div>
        </div>
        {modelsQuery.isLoading ? (
          <LoadingState label="Loading model registry" className="p-5" />
        ) : modelsQuery.isError ? (
          <ErrorState
            className="m-4"
            title="Model registry is unavailable"
            description={modelsQuery.error instanceof Error ? modelsQuery.error.message : "The ML API did not respond."}
            onRetry={() => void modelsQuery.refetch()}
          />
        ) : models.length === 0 ? (
          <EmptyState
            title="No model versions"
            description="Queue a training job, then run the ml-training task. Statistical baselines are registered without an artifact; Isolation Forest artifacts are checksum-verified."
            icon={Cpu}
          />
        ) : (
          <div>
            {models.map((model) => (
              <ModelRow
                key={`${model.name}-${model.version}`}
                model={model}
                onPromote={(item) => promoteMutation.mutate(item)}
                onRollback={(item) => rollbackMutation.mutate(item)}
                busy={busy}
              />
            ))}
          </div>
        )}
      </Panel>

      <div className="grid gap-4 border bg-card/50 p-4 sm:grid-cols-3 sm:p-5">
        <div className="flex gap-3">
          <Cpu className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          <p className="text-xs leading-5 text-muted-foreground">
            Tenant identity comes only from the verified bearer session. Machine and tag filters are validated against
            organization-scoped data.
          </p>
        </div>
        <div className="flex gap-3">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning-foreground dark:text-warning" aria-hidden="true" />
          <p className="text-xs leading-5 text-muted-foreground">
            A finding is a statistical observation, not a confirmed failure or maintenance instruction. Inspect the asset
            before acting.
          </p>
        </div>
        <div className="flex gap-3">
          <BrainCircuit className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
          <p className="text-xs leading-5 text-muted-foreground">
            Supervised classifiers return no probability until labelled data meets the eligibility gate. The engine never
            invents confidence.
          </p>
        </div>
      </div>

      <FindingDialog
        finding={selectedFinding}
        onClose={() => setSelectedFinding(null)}
        onFeedback={(value) => feedbackMutation.mutate(value)}
        onAcknowledge={() => acknowledgeMutation.mutate()}
        onResolve={() => resolveMutation.mutate()}
        busy={busy}
      />
    </div>
  );
}

function FactoryIcon({ className, "aria-hidden": ariaHidden }: { className?: string; "aria-hidden"?: boolean }) {
  return <Cpu className={cn(className)} aria-hidden={ariaHidden} />;
}
